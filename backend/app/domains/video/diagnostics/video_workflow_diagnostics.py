from __future__ import annotations

from backend.app.dtos.video import VideoDiagnosticDto, VideoDiagnosticResultDto, VideoStageResultDto
from backend.app.domains.video.video_dtos import video_workflow_diagnostic


def video_stage_result_diagnostic(
    *,
    stage: str,
    status: str,
    result: VideoStageResultDto | VideoDiagnosticResultDto,
    profile: str = "",
) -> VideoDiagnosticDto:
    return video_workflow_diagnostic(
        stage,
        status,
        profile=profile,
        result=result,
    )


def video_interruption_diagnostic(
    *,
    stage: str,
    action: str,
    safe_boundary: str,
    status: str,
) -> VideoDiagnosticDto:
    return video_workflow_diagnostic(
        stage,
        status,
        profile="interruption",
        result={"scan_phase": stage, "status": status, "safe_boundary": safe_boundary, "action": action},
    )
