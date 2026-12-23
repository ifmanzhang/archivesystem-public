from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse, StreamingResponse

from backend.app.app_host.error_handlers import create_api_router
from backend.app.app_host.openapi_responses import binary_response_docs
from backend.app.core.errors import NotFoundError
from ..api_models import AssetResponse, VideoLutSelectionRequest, VideoLutStatusResponse, VideoProxyStatusResponse, VideoShotsResponse
from backend.app.domains.video.video_workflow_service import VideoWorkflowService


def create_video_router(
    require_video_service: Callable[[], VideoWorkflowService],
) -> APIRouter:
    router = create_api_router()

    @router.post("/api/videos/{asset_id}/proxy", response_model=VideoProxyStatusResponse)
    def api_generate_video_proxy(
        asset_id: str,
        svc: VideoWorkflowService = Depends(require_video_service),
    ) -> dict[str, Any]:
        cached = svc.video_proxy_file(asset_id)
        if cached:
            return {"asset_id": asset_id, "status": "ready", "cached": True}
        raise HTTPException(
            status_code=410,
            detail="persistent video proxy generation is disabled; use /api/videos/process for indexing and /api/videos/{asset_id}/stream for playback",
        )

    @router.get(
        "/api/videos/{asset_id}/proxy",
        response_class=Response,
        responses=binary_response_docs("video/mp4"),
    )
    def api_video_proxy(asset_id: str, svc: VideoWorkflowService = Depends(require_video_service)):
        result = svc.video_proxy_file(asset_id)
        if not result:
            raise NotFoundError("video proxy not found")
        path, media_type = result
        return FileResponse(path, media_type=media_type)

    @router.get(
        "/api/videos/{asset_id}/keyframe",
        response_class=Response,
        responses=binary_response_docs("image/jpeg"),
    )
    def api_video_keyframe(
        asset_id: str,
        segment_id: str | None = None,
        svc: VideoWorkflowService = Depends(require_video_service),
    ):
        result = svc.video_keyframe_file(asset_id, segment_id=segment_id)
        if not result:
            raise NotFoundError("video keyframe not found")
        path, media_type = result
        return FileResponse(path, media_type=media_type)

    @router.get(
        "/api/videos/{asset_id}/stream",
        response_class=Response,
        responses=binary_response_docs(
            "video/*",
            "application/octet-stream",
            include_partial=True,
        ),
    )
    def api_video_stream(asset_id: str, request: Request, svc: VideoWorkflowService = Depends(require_video_service)):
        path, media_type = svc.video_stream_file(asset_id)
        return _range_file_response(path, media_type, request.headers.get("range"))

    @router.get("/api/videos/{asset_id}/shots", response_model=VideoShotsResponse)
    def api_video_shots(asset_id: str, svc: VideoWorkflowService = Depends(require_video_service)) -> dict[str, Any]:
        return svc.video_shots(asset_id)

    @router.get("/api/video-luts/status", response_model=VideoLutStatusResponse)
    def api_video_luts_status(svc: VideoWorkflowService = Depends(require_video_service)) -> dict[str, Any]:
        return svc.video_lut_status()

    @router.post("/api/videos/{asset_id}/lut", response_model=AssetResponse)
    def api_set_video_lut(
        asset_id: str,
        payload: VideoLutSelectionRequest,
        svc: VideoWorkflowService = Depends(require_video_service),
    ) -> dict[str, Any]:
        return svc.set_video_lut(asset_id, payload.lut_file)

    return router


def _range_file_response(path, media_type: str, range_header: str | None):
    file_size = path.stat().st_size
    headers = {"Accept-Ranges": "bytes"}
    if not range_header:
        headers["Content-Length"] = str(file_size)
        return FileResponse(path, media_type=media_type, headers=headers)
    if not range_header.startswith("bytes="):
        raise HTTPException(status_code=416, detail="invalid range")
    raw_range = range_header.removeprefix("bytes=").split(",", 1)[0].strip()
    start_text, _, end_text = raw_range.partition("-")
    try:
        if start_text:
            start = int(start_text)
            end = int(end_text) if end_text else file_size - 1
        else:
            suffix = int(end_text)
            start = max(0, file_size - suffix)
            end = file_size - 1
    except ValueError as exc:
        raise HTTPException(status_code=416, detail="invalid range") from exc
    if start < 0 or end < start or start >= file_size:
        raise HTTPException(status_code=416, detail="range not satisfiable")
    end = min(end, file_size - 1)
    length = end - start + 1
    headers.update(
        {
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Content-Length": str(length),
            "Content-Type": media_type,
        }
    )

    def iterator():
        with path.open("rb") as handle:
            handle.seek(start)
            remaining = length
            while remaining > 0:
                chunk = handle.read(min(1024 * 1024, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk

    return StreamingResponse(iterator(), status_code=206, media_type=media_type, headers=headers)
