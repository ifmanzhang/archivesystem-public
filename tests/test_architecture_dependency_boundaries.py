from __future__ import annotations

import ast
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest


REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_APP = REPO_ROOT / "backend" / "app"
FRONTEND_SRC = REPO_ROOT / "frontend" / "src"
TYPESCRIPT_IMPORT = re.compile(r"\bfrom\s+[\"']([^\"']+)[\"']")
LEGACY_JOB_TABLE_SQL = re.compile(
    r"\b(?:FROM|JOIN|INTO|UPDATE|TABLE)\s+"
    r"(?:IF\s+(?:NOT\s+)?EXISTS\s+)?"
    r"(?:scan_jobs|scan_job_items|job_lifecycle_events)\b",
    re.IGNORECASE,
)

IMPLEMENTATION_ROOTS = (
    BACKEND_APP / "core",
    BACKEND_APP / "domains",
    BACKEND_APP / "infrastructure",
    BACKEND_APP / "maintenance",
)

APPLICATION_BOUNDARIES = {
    "backend.app.api_domain_services",
    "backend.app.api_models",
    "backend.app.main",
    "backend.app.service",
    "backend.app.service_facade_assets",
    "backend.app.service_facade_jobs",
    "backend.app.service_facade_roots",
    "backend.app.service_facade_storage",
    "backend.app.service_facade_video",
    "backend.app.service_registry",
}

# These implementations were physically moved into core/, domains/,
# infrastructure/, or maintenance/.  Reintroducing one of these root modules
# would recreate the old two-path import topology.
RETIRED_ROOT_MODULES = {
    "asset_filters",
    "asset_listing_query",
    "config",
    "coverage",
    "database",
    "database_migrations",
    "database_schema",
    "domain_dtos",
    "errors",
    "folder_stats",
    "ids",
    "image_derivatives",
    "job_lifecycle",
    "jobs",
    "metadata",
    "path_utils",
    "scanner",
    "security",
    "service_facade",
    "storage_maintenance",
    "storage_repository",
    "system_utils",
    "vector_store",
    "video",
    "video_dtos",
    "video_ffmpeg_probe",
}

RETIRED_JOB_RUNTIME_MODULES = {
    "job_items.py",
    "job_lifecycle_copy.py",
    "job_lifecycle_events.py",
    "job_lifecycle_recovery.py",
    "job_lifecycle_scan.py",
    "job_runtime_bridge.py",
    "job_state.py",
}


class DependencyBoundaryTest(unittest.TestCase):
    def test_canonical_backend_entrypoint_cannot_load_the_app_package_twice(self) -> None:
        probe = """
import importlib.util
import json
import sys

import backend.app.main

canonical = {
    name.removeprefix("backend.")
    for name in sys.modules
    if name == "backend.app" or name.startswith("backend.app.")
}
top_level = {
    name
    for name in sys.modules
    if name == "app" or name.startswith("app.")
}
print(json.dumps({
    "duplicate_modules": sorted(canonical & top_level),
    "top_level_app_modules": sorted(top_level),
    "top_level_app_importable": importlib.util.find_spec("app") is not None,
}))
"""
        environment = os.environ.copy()
        environment["PYTHONPATH"] = str(REPO_ROOT)
        completed = subprocess.run(
            [sys.executable, "-c", probe],
            cwd=REPO_ROOT,
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
            check=False,
        )

        self.assertEqual(0, completed.returncode, completed.stderr)
        result = json.loads(completed.stdout.strip().splitlines()[-1])
        self.assertEqual([], result["duplicate_modules"])
        self.assertEqual([], result["top_level_app_modules"])
        self.assertFalse(result["top_level_app_importable"])

    def test_import_parser_expands_from_import_members_for_boundary_checks(self) -> None:
        imported = _imports_from_source(
            "from backend.app import database, service\n"
            "from backend.app.core.config import Settings\n",
            package="backend.app.domains.example",
        )

        self.assertIn("backend.app.database", imported)
        self.assertIn("backend.app.service", imported)
        self.assertIn("backend.app.core.config", imported)
        self.assertNotIn("database", imported)

    def test_implementation_packages_do_not_depend_on_http_or_application_composition(self) -> None:
        offenders: list[str] = []
        for path in _implementation_modules():
            for imported in _imports(path):
                if imported == "backend.app.routes" or imported.startswith("backend.app.routes."):
                    offenders.append(_format_offender(path, imported))
                    continue
                if any(imported == boundary or imported.startswith(f"{boundary}.") for boundary in APPLICATION_BOUNDARIES):
                    offenders.append(_format_offender(path, imported))

        self.assertEqual([], offenders)

    def test_retired_root_modules_stay_removed_and_are_not_imported(self) -> None:
        recreated = sorted(module for module in RETIRED_ROOT_MODULES if (BACKEND_APP / f"{module}.py").exists())
        self.assertEqual([], recreated)

        retired_imports: list[str] = []
        for path in sorted(BACKEND_APP.rglob("*.py")):
            for imported in _imports(path):
                parts = imported.split(".")
                if len(parts) >= 3 and parts[:2] == ["backend", "app"] and parts[2] in RETIRED_ROOT_MODULES:
                    retired_imports.append(_format_offender(path, imported))

        self.assertEqual([], retired_imports)

    def test_legacy_job_runtime_stays_inside_migration_and_rollback_boundary(self) -> None:
        jobs_package = BACKEND_APP / "domains" / "jobs"
        recreated = sorted(
            path.name
            for path in jobs_package.iterdir()
            if path.is_file() and path.name in RETIRED_JOB_RUNTIME_MODULES
        )
        self.assertEqual([], recreated)

        sqlite_compatibility_boundary = BACKEND_APP / "infrastructure" / "sqlite"
        legacy_sql: list[str] = []
        for path in sorted(BACKEND_APP.rglob("*.py")):
            if path.is_relative_to(sqlite_compatibility_boundary):
                continue
            source = path.read_text(encoding="utf-8")
            for match in LEGACY_JOB_TABLE_SQL.finditer(source):
                line = source.count("\n", 0, match.start()) + 1
                legacy_sql.append(f"{path.relative_to(REPO_ROOT).as_posix()}:{line} -> {match.group(0)}")

        self.assertEqual([], legacy_sql)

    def test_workspace_composition_keeps_directory_processing_behind_its_controller(self) -> None:
        workspace_controller = FRONTEND_SRC / "workspace" / "useWorkspaceController.ts"
        directory_controller = FRONTEND_SRC / "workspace" / "useDirectoryProcessingController.ts"
        processing_hook = FRONTEND_SRC / "hooks" / "useProcessingActions.ts"

        workspace_dependencies = _typescript_dependencies(workspace_controller)
        directory_dependencies = _typescript_dependencies(directory_controller)

        self.assertIn(directory_controller, workspace_dependencies)
        self.assertNotIn(processing_hook, workspace_dependencies)
        self.assertIn(processing_hook, directory_dependencies)


def _implementation_modules() -> list[Path]:
    return sorted(path for root in IMPLEMENTATION_ROOTS for path in root.rglob("*.py"))


def _module_name(path: Path) -> str:
    relative = path.relative_to(REPO_ROOT).with_suffix("")
    parts = list(relative.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _imports(path: Path) -> set[str]:
    module_name = _module_name(path)
    package = module_name if path.name == "__init__.py" else module_name.rpartition(".")[0]
    return _imports_from_source(path.read_text(encoding="utf-8"), package=package, filename=str(path))


def _imports_from_source(source: str, *, package: str, filename: str = "<architecture-import-check>") -> set[str]:
    parsed = ast.parse(source, filename=filename)
    imported: set[str] = set()
    for node in ast.walk(parsed):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            raw_name = "." * node.level + (node.module or "")
            resolved = importlib.util.resolve_name(raw_name, package) if node.level else raw_name
            imported.add(resolved)
            imported.update(
                f"{resolved}.{alias.name}"
                for alias in node.names
                if alias.name != "*"
            )
    return imported


def _format_offender(path: Path, imported: str) -> str:
    return f"{path.relative_to(REPO_ROOT).as_posix()} -> {imported}"


def _typescript_dependencies(path: Path) -> set[Path]:
    dependencies: set[Path] = set()
    for specifier in TYPESCRIPT_IMPORT.findall(path.read_text(encoding="utf-8")):
        if not specifier.startswith("."):
            continue
        unresolved = (path.parent / specifier).resolve()
        for candidate in (
            unresolved.with_suffix(".ts"),
            unresolved.with_suffix(".tsx"),
            unresolved / "index.ts",
            unresolved / "index.tsx",
        ):
            if candidate.exists():
                dependencies.add(candidate)
                break
    return dependencies


if __name__ == "__main__":
    unittest.main()
