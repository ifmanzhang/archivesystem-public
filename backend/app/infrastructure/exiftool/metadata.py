from __future__ import annotations

import json
from pathlib import Path
import subprocess
from concurrent.futures import ThreadPoolExecutor
import threading
from typing import Any, Iterable

from PIL import ExifTags

from backend.app.image_support import PIL_IMAGE_EXTENSIONS, open_pillow_image
from backend.app.infrastructure.exiftool.normalization import normalize_exiftool_record, normalize_metadata_value


PIL_PREVIEW_EXTENSIONS = PIL_IMAGE_EXTENSIONS
_READY_MARKER = "{ready}"


def extract_metadata(path: Path, exiftool_path: Path | None = None) -> tuple[dict[str, str], str | None]:
    exiftool_path = _resolve_exiftool_path(exiftool_path)
    if exiftool_path and exiftool_path.exists():
        return _extract_with_exiftool(path, exiftool_path)
    return _extract_with_pillow(path), None


def extract_metadata_batch(
    paths: Iterable[Path],
    exiftool_path: Path | None = None,
) -> dict[Path, tuple[dict[str, str], str | None]]:
    path_list = [Path(path) for path in paths]
    if not path_list:
        return {}
    exiftool_path = _resolve_exiftool_path(exiftool_path)
    if not exiftool_path or not exiftool_path.exists():
        return {path: extract_metadata(path, exiftool_path) for path in path_list}

    command = _exiftool_command_many(path_list, exiftool_path)
    use_shell = exiftool_path.suffix.lower() in {".bat", ".cmd"}
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(60, 5 * len(path_list)),
            check=False,
            shell=use_shell,
        )
    except Exception as exc:
        detail = f"ExifTool batch metadata extraction failed: {exc}"
        return {path: (_extract_with_pillow(path), detail) for path in path_list}

    detail = None
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or "ExifTool batch metadata extraction failed"
    return _metadata_results_from_stdout(path_list, result.stdout, detail=detail)


class ExifToolStayOpenSession:
    def __init__(self, exiftool_path: Path | None, batch_timeout_seconds: float | None = None):
        self.exiftool_path = _resolve_exiftool_path(exiftool_path)
        self.process: subprocess.Popen[str] | None = None
        self.batch_timeout_seconds = batch_timeout_seconds

    @property
    def available(self) -> bool:
        return bool(self.exiftool_path and self.exiftool_path.exists())

    def __enter__(self) -> "ExifToolStayOpenSession":
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def start(self) -> None:
        if not self.available or self.process is not None:
            return
        assert self.exiftool_path is not None
        parts = [str(self.exiftool_path), "-stay_open", "True", "-@", "-"]
        use_shell = self.exiftool_path.suffix.lower() in {".bat", ".cmd"}
        command = subprocess.list2cmdline(parts) if use_shell else parts
        self.process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=use_shell,
        )

    def extract_batch(self, paths: Iterable[Path]) -> dict[Path, tuple[dict[str, str], str | None]]:
        path_list = [Path(path) for path in paths]
        if not path_list:
            return {}
        if not self.process:
            self.start()
        if not self.process or not self.process.stdin or not self.process.stdout:
            return extract_metadata_batch(path_list, self.exiftool_path)
        try:
            args = [
                "-json",
                "-n",
                "-G1",
                "-api",
                "largefilesupport=1",
                *[str(path) for path in path_list],
                "-execute",
            ]
            self.process.stdin.write("\n".join(args) + "\n")
            self.process.stdin.flush()
            timeout = self.batch_timeout_seconds or _metadata_batch_timeout_seconds(path_list)
            stdout = self._read_stdout_until_ready(timeout)
            return _metadata_results_from_stdout(path_list, stdout, detail=None)
        except Exception as exc:
            detail = f"ExifTool stay-open metadata extraction failed: {exc}"
            return {path: (_extract_with_pillow(path), detail) for path in path_list}

    def _read_stdout_until_ready(self, timeout_seconds: float) -> str:
        process = self.process
        if not process or not process.stdout:
            raise RuntimeError("ExifTool stay-open process is not running")
        result: dict[str, Any] = {"lines": [], "error": None}
        done = threading.Event()

        def reader() -> None:
            try:
                lines: list[str] = []
                while True:
                    line = process.stdout.readline()
                    if line == "":
                        raise RuntimeError("ExifTool stay-open process closed unexpectedly")
                    if line.strip() == _READY_MARKER:
                        break
                    lines.append(line)
                result["lines"] = lines
            except Exception as exc:
                result["error"] = exc
            finally:
                done.set()

        thread = threading.Thread(target=reader, name="exiftool-stay-open-reader", daemon=True)
        thread.start()
        if not done.wait(timeout_seconds):
            self._stop_process(force=True)
            done.wait(2)
            raise TimeoutError(f"ExifTool stay-open batch timed out after {timeout_seconds:.0f}s")
        if result["error"]:
            raise result["error"]
        return "".join(result["lines"])

    def close(self) -> None:
        self._stop_process(force=False)

    def _stop_process(self, *, force: bool) -> None:
        process = self.process
        self.process = None
        if not process:
            return
        if not force:
            try:
                if process.stdin:
                    process.stdin.write("-stay_open\nFalse\n")
                    process.stdin.flush()
                    process.stdin.close()
            except Exception:
                pass
            try:
                process.wait(timeout=5)
                return
            except Exception:
                pass
        try:
            process.terminate()
            process.wait(timeout=2)
        except Exception:
            try:
                process.kill()
            except Exception:
                pass


class MetadataBatchExtractor:
    def __init__(self, exiftool_path: Path | None, workers: int = 1):
        self.exiftool_path = _resolve_exiftool_path(exiftool_path)
        self.workers = max(1, int(workers or 1))
        self._sessions: list[ExifToolStayOpenSession] = []
        self._executor: ThreadPoolExecutor | None = None

    def __enter__(self) -> "MetadataBatchExtractor":
        if self.exiftool_path and self.exiftool_path.exists():
            for _ in range(self.workers):
                session = ExifToolStayOpenSession(self.exiftool_path)
                session.start()
                if session.process:
                    self._sessions.append(session)
            if len(self._sessions) > 1:
                self._executor = ThreadPoolExecutor(max_workers=len(self._sessions))
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def extract_batch(self, paths: Iterable[Path]) -> dict[Path, tuple[dict[str, str], str | None]]:
        path_list = [Path(path) for path in paths]
        if not path_list:
            return {}
        if not self._sessions:
            return extract_metadata_batch(path_list, self.exiftool_path)
        if len(self._sessions) == 1 or len(path_list) == 1:
            return self._sessions[0].extract_batch(path_list)
        chunks = _split_paths(path_list, len(self._sessions))
        assert self._executor is not None
        futures = [
            self._executor.submit(session.extract_batch, chunk)
            for session, chunk in zip(self._sessions, chunks)
            if chunk
        ]
        results: dict[Path, tuple[dict[str, str], str | None]] = {}
        for future in futures:
            results.update(future.result())
        return results

    def close(self) -> None:
        if self._executor:
            self._executor.shutdown(wait=True)
            self._executor = None
        for session in self._sessions:
            session.close()
        self._sessions = []


def _extract_with_exiftool(path: Path, exiftool_path: Path) -> tuple[dict[str, str], str | None]:
    command = _exiftool_command(path, exiftool_path)
    use_shell = exiftool_path.suffix.lower() in {".bat", ".cmd"}
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
        shell=use_shell,
    )
    if result.returncode != 0:
        fallback = _extract_with_pillow(path)
        detail = result.stderr.strip() or result.stdout.strip() or "ExifTool metadata extraction failed"
        return fallback, detail
    try:
        records = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        return _extract_with_pillow(path), f"ExifTool JSON parse failed: {exc}"
    if not records:
        return _extract_with_pillow(path), "ExifTool returned no metadata"
    return normalize_exiftool_record(records[0]), None


def _exiftool_command(path: Path, exiftool_path: Path):
    return _exiftool_command_many([path], exiftool_path)


def _exiftool_command_many(paths: list[Path], exiftool_path: Path):
    parts = [
        str(exiftool_path),
        "-json",
        "-n",
        "-G1",
        "-a",
        "-api",
        "largefilesupport=1",
        *[str(path) for path in paths],
    ]
    if exiftool_path.suffix.lower() in {".bat", ".cmd"}:
        return subprocess.list2cmdline(parts)
    return parts


def _resolve_exiftool_path(exiftool_path: Path | None) -> Path | None:
    if exiftool_path and not exiftool_path.suffix and Path(f"{exiftool_path}.bat").exists():
        return Path(f"{exiftool_path}.bat")
    return exiftool_path


def _metadata_results_from_stdout(
    path_list: list[Path],
    stdout: str,
    *,
    detail: str | None,
) -> dict[Path, tuple[dict[str, str], str | None]]:
    try:
        records = json.loads(stdout) if stdout.strip() else []
    except json.JSONDecodeError as exc:
        parse_detail = f"ExifTool batch JSON parse failed: {exc}"
        return {path: (_extract_with_pillow(path), parse_detail) for path in path_list}

    by_key: dict[str, Path] = {}
    for path in path_list:
        by_key[str(path)] = path
        try:
            by_key[str(path.resolve())] = path
        except Exception:
            pass

    results: dict[Path, tuple[dict[str, str], str | None]] = {}
    for record in records:
        source = record.get("SourceFile")
        path = by_key.get(str(source)) if source else None
        if path is None and source:
            try:
                path = by_key.get(str(Path(str(source)).resolve()))
            except Exception:
                path = None
        if path is None:
            continue
        results[path] = (normalize_exiftool_record(record), None)

    for path in path_list:
        if path not in results:
            results[path] = (_extract_with_pillow(path), detail or "ExifTool returned no metadata for this file")
    return results


def _split_paths(paths: list[Path], workers: int) -> list[list[Path]]:
    chunk_size = max(1, (len(paths) + workers - 1) // workers)
    return [paths[index : index + chunk_size] for index in range(0, len(paths), chunk_size)]


def _metadata_batch_timeout_seconds(paths: list[Path]) -> float:
    return float(max(90, min(300, 6 * max(1, len(paths)))))


def _extract_with_pillow(path: Path) -> dict[str, str]:
    if path.suffix.lower() not in PIL_PREVIEW_EXTENSIONS:
        return {}
    try:
        with open_pillow_image(path) as image:
            raw_exif = image.getexif()
            width, height = image.size
    except Exception:
        return {}

    tag_names = {value: key for key, value in ExifTags.TAGS.items()}
    metadata: dict[str, str] = {
        "image_width": str(width),
        "image_height": str(height),
    }
    mapping = {
        "Make": "camera_make",
        "Model": "camera_model",
        "LensModel": "lens_model",
        "DateTimeOriginal": "shot_at",
        "ISOSpeedRatings": "iso",
        "FNumber": "aperture",
        "ExposureTime": "shutter_speed",
        "FocalLength": "focal_length",
    }
    for exif_name, output_key in mapping.items():
        tag_id = tag_names.get(exif_name)
        if tag_id and tag_id in raw_exif:
            metadata[output_key] = normalize_metadata_value(output_key, raw_exif.get(tag_id))
    return metadata
