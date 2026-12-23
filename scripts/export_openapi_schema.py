from __future__ import annotations

import argparse
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = REPO_ROOT / "backend" / "requirements.txt"
SCHEMA_PACKAGES = ("fastapi", "pydantic")


def main() -> int:
    parser = argparse.ArgumentParser(description="Export ArchiveSystem's OpenAPI schema deterministically.")
    parser.add_argument("--output", type=Path, required=True, help="Destination JSON file")
    args = parser.parse_args()

    schema = _build_openapi_schema()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(schema, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


def _build_openapi_schema() -> dict[str, Any]:
    _assert_schema_toolchain()
    with tempfile.TemporaryDirectory(prefix="archivesystem-openapi-") as app_data:
        os.environ["ARCHIVE_APP_DATA"] = app_data
        os.environ["ARCHIVE_EMBEDDING_BACKEND"] = "deterministic"
        os.environ["ARCHIVE_OPENCLIP_AUTO_DOWNLOAD"] = "0"
        os.environ["ARCHIVE_OPENCLIP_OFFLINE"] = "1"
        os.environ["ARCHIVE_OPENCLIP_PRELOAD_ON_STARTUP"] = "0"
        os.environ["ARCHIVE_DINOV2_ENABLED"] = "0"

        if str(REPO_ROOT) not in sys.path:
            sys.path.insert(0, str(REPO_ROOT))

        from backend.app.app_host.composition import create_app, get_app_container
        from backend.app.core.config import load_settings
        from backend.app.infrastructure.vector_store import InMemoryVectorStore

        app = create_app(settings=load_settings(), vector_store=InMemoryVectorStore())
        container = get_app_container(app)
        try:
            return app.openapi()
        finally:
            container.service.close()


def _assert_schema_toolchain() -> None:
    if sys.version_info[:2] != (3, 12):
        raise RuntimeError(
            "OpenAPI export requires the project's Python 3.12 environment; "
            "run through scripts/windows/verify.ps1, conda run -n archivesystem, "
            "or set ARCHIVE_PYTHON to that interpreter"
        )

    requirements = REQUIREMENTS.read_text(encoding="utf-8")
    for package in SCHEMA_PACKAGES:
        match = re.search(rf"(?im)^{re.escape(package)}==(?P<version>[^\s#]+)", requirements)
        if match is None:
            raise RuntimeError(f"backend/requirements.txt must exact-pin {package} for OpenAPI generation")
        expected = match.group("version")
        try:
            actual = version(package)
        except PackageNotFoundError as exc:
            raise RuntimeError(f"{package} is not installed in the OpenAPI generation environment") from exc
        if actual != expected:
            raise RuntimeError(
                f"OpenAPI generation toolchain mismatch: {package}=={expected} is required, "
                f"but the selected Python has {actual}"
            )


if __name__ == "__main__":
    raise SystemExit(main())
