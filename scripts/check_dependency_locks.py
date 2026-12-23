from __future__ import annotations

import argparse
import hashlib
from importlib import metadata as importlib_metadata
import json
import os
import platform
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any
from urllib.parse import unquote, urlsplit


REPO_ROOT = Path(__file__).resolve().parents[1]
METADATA_PATH = REPO_ROOT / "config" / "dependency-locks.json"

TARGET = {
    "operating_system": "windows",
    "architecture": "x86_64",
    "conda_platform": "win-64",
    "python_implementation": "CPython",
    "python_version": "3.12.13",
}
GENERATORS = {
    "conda-lock": "4.0.2",
    "pip-tools": "7.5.3",
}
SOURCE_PATHS = {
    "environment.yml",
    "backend/requirements.txt",
    "backend/requirements-dev.txt",
    "backend/requirements-windows.in",
    "backend/requirements-dev-windows.in",
}
LOCK_PATHS = {
    "conda-lock.yml",
    "conda-win-64.lock",
    "backend/requirements-windows.lock.txt",
    "backend/requirements-dev-windows.lock.txt",
}
CONDA_RUNTIME_OWNERS = {
    "python",
    "nodejs",
    "pip",
    "setuptools",
    "wheel",
    "packaging",
    "tzdata",
    "ffmpeg",
    "exiftool",
}
CUDA_INDEX = "https://download.pytorch.org/whl/cu128"
CUDA_PACKAGES = {
    "torch": "2.11.0+cu128",
    "torchvision": "0.26.0+cu128",
}
DEV_ONLY_PACKAGES = {"httpcore", "httpx", "ruff"}
CONDA_PYTHON_OWNERS = {"pip", "setuptools", "wheel", "packaging"}
CONDA_VERSION_IDENTICAL_DISTRIBUTIONS = {"pip", "setuptools", "wheel", "packaging"}
CONDA_REPLACED_BY_PIP = {"tzdata"}
HASH_RE = re.compile(r"--hash=sha256:([0-9a-f]{64})(?=\s|$)")
EXPLICIT_HASH_RE = re.compile(r"#(?:[0-9a-f]{32}|[0-9a-f]{64})$")


def canonical_package_name(value: str) -> str:
    return re.sub(r"[-_.]+", "-", value).lower()


def conda_tzdata_to_pypi(value: str) -> str:
    match = re.fullmatch(r"(\d{4})([a-z])", value)
    return f"{match.group(1)}.{ord(match.group(2)) - ord('a') + 1}" if match else value


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def dependency_source_names(path: Path, seen: set[Path] | None = None) -> set[str]:
    seen = seen or set()
    path = path.resolve()
    if path in seen:
        return set()
    seen.add(path)
    names: set[str] = set()
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("--"):
            continue
        include = re.match(r"^-r\s+(.+)$", line)
        if include:
            names.update(dependency_source_names(path.parent / include.group(1).strip(), seen))
            continue
        requirement = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^]]+\])?\s*(?:===|==|~=|!=|<=|>=|<|>|@)", line)
        if requirement:
            names.add(canonical_package_name(requirement.group(1)))
    return names


def conda_direct_names(text: str) -> set[str]:
    names: set[str] = set()
    in_dependencies = False
    for raw_line in text.splitlines():
        if raw_line == "dependencies:":
            in_dependencies = True
            continue
        if in_dependencies and raw_line and not raw_line.startswith((" ", "#")):
            break
        if not in_dependencies:
            continue
        match = re.match(r"^\s+-\s+([A-Za-z0-9][A-Za-z0-9._-]*)", raw_line)
        if match:
            names.add(canonical_package_name(match.group(1)))
    return names


def parse_unified_conda_lock(text: str) -> tuple[dict[str, dict[str, str]], list[str]]:
    errors: list[str] = []
    packages: dict[str, dict[str, str]] = {}
    declared_platforms = re.findall(r"(?m)^  platform: (\S+)$", text)
    if not declared_platforms:
        errors.append("conda-lock.yml has no package platform declarations")
    unexpected_platforms = sorted(set(declared_platforms) - {"win-64"})
    if unexpected_platforms:
        errors.append(f"conda-lock.yml contains unsupported platforms: {unexpected_platforms}")
    if not re.search(r"(?m)^  platforms:\s*\n  - win-64$", text):
        errors.append("conda-lock.yml metadata must declare only win-64")

    for match in re.finditer(r"(?ms)^- name: (?P<name>[^\n]+)\n(?P<body>.*?)(?=^- name: |\Z)", text):
        name = canonical_package_name(match.group("name").strip(" '\""))
        body = match.group("body")
        record: dict[str, str] = {}
        for field in ("version", "manager", "platform", "url"):
            value = re.search(rf"(?m)^  {field}: (.+)$", body)
            if value:
                record[field] = value.group(1).strip(" '\"")
        md5 = re.search(r"(?m)^    md5: ([0-9a-f]{32})$", body)
        sha256 = re.search(r"(?m)^    sha256: ([0-9a-f]{64})$", body)
        if md5:
            record["md5"] = md5.group(1)
        if sha256:
            record["sha256"] = sha256.group(1)
        url_record = conda_record_from_url(record.get("url", ""))
        if url_record is None:
            errors.append(f"cannot parse unified Conda package URL for {name}")
        else:
            record["build"] = url_record["build"]
            if url_record["name"] != name or url_record["version"] != record.get("version"):
                errors.append(f"unified Conda package fields disagree with URL for {name}")
        if name in packages:
            errors.append(f"conda-lock.yml duplicates package {name}")
        packages[name] = record

    if not packages:
        errors.append("conda-lock.yml contains no packages")
    for name, record in packages.items():
        if record.get("manager") != "conda":
            errors.append(f"conda package {name} is not owned by manager=conda")
        if record.get("platform") != "win-64":
            errors.append(f"conda package {name} is not locked for win-64")
        url = record.get("url", "")
        if not re.match(r"^https://conda\.anaconda\.org/conda-forge/(?:win-64|noarch)/", url):
            errors.append(f"conda package {name} has unsupported URL {url!r}")
        if not record.get("md5") or not record.get("sha256"):
            errors.append(f"conda package {name} must have md5 and sha256 hashes")
    return packages, errors


def validate_explicit_conda_lock(text: str) -> list[str]:
    errors: list[str] = []
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if "# platform: win-64" not in lines:
        errors.append("explicit Conda lock must declare platform win-64")
    if "@EXPLICIT" not in lines:
        errors.append("explicit Conda lock is missing @EXPLICIT")
    urls = [line for line in lines if not line.startswith(("#", "@"))]
    if not urls:
        errors.append("explicit Conda lock contains no package URLs")
    for url in urls:
        if not re.match(r"^https://conda\.anaconda\.org/conda-forge/(?:win-64|noarch)/", url):
            errors.append(f"explicit Conda lock has unsupported URL {url!r}")
        if not EXPLICIT_HASH_RE.search(url):
            errors.append(f"explicit Conda URL has no package hash: {url!r}")
        if re.search(r"/(?:linux|osx|linux-aarch64|linux-ppc64le)-", url):
            errors.append(f"explicit Conda lock contains foreign platform URL {url!r}")
    return errors


def conda_record_from_url(url: str) -> dict[str, str] | None:
    file_name = Path(unquote(urlsplit(url).path)).name
    if file_name.endswith(".tar.bz2"):
        stem = file_name[: -len(".tar.bz2")]
    elif file_name.endswith(".conda"):
        stem = file_name[: -len(".conda")]
    else:
        return None
    parts = stem.rsplit("-", 2)
    if len(parts) != 3:
        return None
    name, version, build = parts
    return {
        "name": canonical_package_name(name),
        "version": version,
        "build": build,
    }


def parse_explicit_conda_records(text: str) -> tuple[dict[str, dict[str, str]], list[str]]:
    errors = validate_explicit_conda_lock(text)
    records: dict[str, dict[str, str]] = {}
    for line in text.splitlines():
        url = line.strip()
        if not url or url.startswith(("#", "@")):
            continue
        record = conda_record_from_url(url)
        if record is None:
            errors.append(f"cannot parse explicit Conda package URL {url!r}")
            continue
        archive_url, _, package_hash = url.partition("#")
        record["url"] = archive_url
        if re.fullmatch(r"[0-9a-f]{32}", package_hash):
            record["md5"] = package_hash
        elif re.fullmatch(r"[0-9a-f]{64}", package_hash):
            record["sha256"] = package_hash
        canonical_name = record.pop("name")
        if canonical_name in records:
            errors.append(f"explicit Conda lock duplicates package {canonical_name}")
        records[canonical_name] = record
    return records, errors


def compare_conda_records(
    unified: dict[str, dict[str, str]],
    explicit: dict[str, dict[str, str]],
) -> list[str]:
    errors: list[str] = []
    if set(unified) != set(explicit):
        errors.append("unified and explicit Conda package name sets differ")
    for name in set(unified) & set(explicit):
        hash_field = "md5" if explicit[name].get("md5") else "sha256"
        unified_identity = (
            unified[name].get("version"),
            unified[name].get("build"),
            unified[name].get("url"),
            unified[name].get(hash_field),
        )
        explicit_identity = (
            explicit[name].get("version"),
            explicit[name].get("build"),
            explicit[name].get("url"),
            explicit[name].get(hash_field),
        )
        if unified_identity != explicit_identity:
            errors.append(f"unified and explicit Conda package {name} differ: {unified_identity!r} != {explicit_identity!r}")
    return errors


def explicit_conda_urls(text: str) -> set[str]:
    return {line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith(("#", "@"))}


def logical_requirement_lines(text: str) -> list[str]:
    result: list[str] = []
    pending = ""
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.endswith("\\"):
            pending += line[:-1].strip() + " "
            continue
        result.append((pending + line).strip())
        pending = ""
    if pending:
        result.append(pending.strip())
    return result


def parse_pip_lock(text: str, label: str) -> tuple[dict[str, dict[str, Any]], list[str]]:
    errors: list[str] = []
    packages: dict[str, dict[str, Any]] = {}
    if f"--extra-index-url {CUDA_INDEX}" not in text:
        errors.append(f"{label} does not retain the CUDA 12.8 index")
    if "--only-binary :all:" not in text:
        errors.append(f"{label} must install wheels only")
    if re.search(r"(?m)^--find-links\b", text):
        errors.append(f"{label} leaks a local wheelhouse into the committed lock")
    if re.search(r"(?m)^#    pip-compile .*--allow-unsafe", text):
        errors.append(f"{label} must leave pip/setuptools/wheel ownership to Conda")

    for line in logical_requirement_lines(text):
        if line.startswith("--"):
            continue
        match = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s;]+)", line)
        if not match:
            errors.append(f"{label} contains a non-exact requirement: {line!r}")
            continue
        name = canonical_package_name(match.group(1))
        version = match.group(2)
        hashes = HASH_RE.findall(line)
        if not hashes:
            errors.append(f"{label} package {name} has no sha256 hash")
        if len(hashes) != line.count("--hash="):
            errors.append(f"{label} package {name} has a malformed hash")
        if name in packages:
            errors.append(f"{label} duplicates package {name}")
        packages[name] = {"version": version, "hashes": set(hashes)}

    if not packages:
        errors.append(f"{label} contains no packages")
    for unsafe_name in CONDA_PYTHON_OWNERS:
        if unsafe_name in packages:
            errors.append(f"{label} must not own Conda bootstrap package {unsafe_name}")
    for name, version in CUDA_PACKAGES.items():
        if packages.get(name, {}).get("version") != version:
            errors.append(f"{label} must pin {name}=={version}")
    return packages, errors


def _load_metadata(errors: list[str]) -> dict[str, Any]:
    try:
        value = json.loads(METADATA_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"cannot read dependency lock metadata: {exc}")
        return {}
    if not isinstance(value, dict):
        errors.append("dependency lock metadata must be a JSON object")
        return {}
    return value


def _check_metadata(metadata: dict[str, Any], errors: list[str]) -> None:
    if metadata.get("schema_version") != 1:
        errors.append("dependency lock metadata schema_version must be 1")
    if metadata.get("target") != TARGET:
        errors.append(f"dependency lock target mismatch: expected {TARGET!r}")
    generator_versions = {name: value.get("version") for name, value in metadata.get("generators", {}).items() if isinstance(value, dict)}
    if generator_versions != GENERATORS:
        errors.append(f"dependency lock generator mismatch: expected {GENERATORS!r}")
    ownership = metadata.get("ownership", {})
    if {canonical_package_name(name) for name in ownership.get("conda", [])} != CONDA_RUNTIME_OWNERS:
        errors.append("metadata Conda ownership does not match environment.yml")
    if ownership.get("pip_cuda_index") != CUDA_INDEX:
        errors.append("metadata CUDA index mismatch")
    if {canonical_package_name(name) for name in ownership.get("pip_replaces_conda", [])} != CONDA_REPLACED_BY_PIP:
        errors.append("metadata Conda-to-PyPI replacement ownership mismatch")
    if ownership.get("pip_profiles") != {
        "runtime": "backend/requirements-windows.lock.txt",
        "dev": "backend/requirements-dev-windows.lock.txt",
    }:
        errors.append("metadata pip profile mapping mismatch")

    for inventory_name, expected_paths in (("sources", SOURCE_PATHS), ("locks", LOCK_PATHS)):
        inventory = metadata.get(inventory_name)
        if not isinstance(inventory, dict):
            errors.append(f"metadata {inventory_name} must be an object")
            continue
        if set(inventory) != expected_paths:
            errors.append(f"metadata {inventory_name} paths mismatch: expected {sorted(expected_paths)}, got {sorted(inventory)}")
        for relative_path, expected_hash in inventory.items():
            path = REPO_ROOT / relative_path
            if not path.is_file():
                errors.append(f"metadata {inventory_name} file is missing: {relative_path}")
                continue
            actual_hash = file_sha256(path)
            if actual_hash != expected_hash:
                errors.append(f"metadata {inventory_name} hash mismatch for {relative_path}: expected {expected_hash}, got {actual_hash}")

    commands = "\n".join(
        str(value)
        for generator in metadata.get("generators", {}).values()
        if isinstance(generator, dict)
        for key, value in generator.items()
        if key.endswith("command")
    )
    for required in (
        "--generate-hashes",
        "--only-binary=:all:",
        "--platform win-64",
        "--unsafe-package packaging",
        "--unsafe-package setuptools",
    ):
        if required not in commands:
            errors.append(f"generator commands do not record required option {required}")
    if "--allow-unsafe" in commands:
        errors.append("generator commands must not use --allow-unsafe")
    if "--unsafe-package tzdata" in commands:
        errors.append("tzdata must remain in the hashed pip lock for pandas on Windows")
    if re.search(r"[A-Z]:\\Users\\", commands, re.I):
        errors.append("generator commands must not contain an absolute user path")


def check_dependency_locks() -> list[str]:
    errors: list[str] = []
    metadata = _load_metadata(errors)
    if metadata:
        _check_metadata(metadata, errors)

    environment_text = (REPO_ROOT / "environment.yml").read_text(encoding="utf-8")
    if not re.search(r"(?m)^platforms:\s*\n  - win-64$", environment_text):
        errors.append("environment.yml must declare only win-64")
    if not re.search(r"(?m)^  - python=3\.12\.13$", environment_text):
        errors.append("environment.yml must pin CPython 3.12.13")
    direct_conda = conda_direct_names(environment_text)
    if direct_conda != CONDA_RUNTIME_OWNERS:
        errors.append(f"environment.yml Conda ownership mismatch: expected {sorted(CONDA_RUNTIME_OWNERS)}, got {sorted(direct_conda)}")

    unified_text = (REPO_ROOT / "conda-lock.yml").read_text(encoding="utf-8")
    conda_packages, conda_errors = parse_unified_conda_lock(unified_text)
    errors.extend(conda_errors)
    missing_conda = CONDA_RUNTIME_OWNERS - set(conda_packages)
    if missing_conda:
        errors.append(f"conda-lock.yml misses direct packages: {sorted(missing_conda)}")
    if conda_packages.get("python", {}).get("version") != "3.12.13":
        errors.append("conda-lock.yml must resolve python==3.12.13")
    setuptools_version = conda_packages.get("setuptools", {}).get("version", "")
    try:
        setuptools_major = int(setuptools_version.split(".", 1)[0])
    except ValueError:
        setuptools_major = 999
    if setuptools_major >= 82:
        errors.append("Conda setuptools must satisfy torch's setuptools<82 constraint")

    explicit_text = (REPO_ROOT / "conda-win-64.lock").read_text(encoding="utf-8")
    explicit_records, explicit_errors = parse_explicit_conda_records(explicit_text)
    errors.extend(explicit_errors)
    errors.extend(compare_conda_records(conda_packages, explicit_records))
    for name in CONDA_RUNTIME_OWNERS:
        if not re.search(rf"/(?:win-64|noarch)/{re.escape(name)}-", explicit_text, re.I):
            errors.append(f"explicit Conda lock misses direct package {name}")

    runtime_input = REPO_ROOT / "backend" / "requirements-windows.in"
    dev_input = REPO_ROOT / "backend" / "requirements-dev-windows.in"
    runtime_direct = dependency_source_names(runtime_input)
    dev_direct = dependency_source_names(dev_input)
    runtime_text = (REPO_ROOT / "backend" / "requirements-windows.lock.txt").read_text(encoding="utf-8")
    dev_text = (REPO_ROOT / "backend" / "requirements-dev-windows.lock.txt").read_text(encoding="utf-8")
    runtime_packages, runtime_errors = parse_pip_lock(runtime_text, "runtime pip lock")
    dev_packages, dev_errors = parse_pip_lock(dev_text, "dev pip lock")
    errors.extend(runtime_errors)
    errors.extend(dev_errors)

    for label, direct, locked in (
        ("runtime", runtime_direct, runtime_packages),
        ("dev", dev_direct, dev_packages),
    ):
        missing = direct - set(locked)
        if missing:
            errors.append(f"{label} pip lock misses direct dependencies: {sorted(missing)}")

    for name, runtime_record in runtime_packages.items():
        dev_record = dev_packages.get(name)
        if dev_record != runtime_record:
            errors.append(f"dev pip lock drifts from runtime package {name}")
    if set(dev_packages) - set(runtime_packages) != DEV_ONLY_PACKAGES:
        errors.append(f"dev pip lock package difference mismatch: expected {sorted(DEV_ONLY_PACKAGES)}")

    for label, packages in (("runtime", runtime_packages), ("dev", dev_packages)):
        overlap = set(conda_packages) & set(packages)
        if overlap != CONDA_REPLACED_BY_PIP:
            errors.append(f"{label} Conda-to-PyPI replacement mismatch: expected {sorted(CONDA_REPLACED_BY_PIP)}, got {sorted(overlap)}")
        expected_tzdata = conda_tzdata_to_pypi(conda_packages.get("tzdata", {}).get("version", ""))
        if packages.get("tzdata", {}).get("version") != expected_tzdata:
            errors.append(f"{label} pip lock tzdata must match Conda timezone data version {expected_tzdata}")
    return errors


def _installed_conda_records() -> tuple[list[dict[str, Any]], list[str]]:
    errors: list[str] = []
    conda_executable = os.environ.get("CONDA_EXE") or shutil.which("conda")
    if not conda_executable:
        return [], ["cannot inspect installed packages because conda is not available"]
    result = subprocess.run(
        [conda_executable, "list", "--prefix", sys.prefix, "--json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        return [], [f"conda list failed with exit code {result.returncode}: {result.stderr.strip()}"]
    try:
        value = json.loads(result.stdout.lstrip("\ufeff"))
    except json.JSONDecodeError as exc:
        return [], [f"conda list returned invalid JSON: {exc}"]
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        errors.append("conda list JSON must be an array of package records")
        return [], errors
    return value, errors


def _installed_explicit_conda_urls() -> tuple[set[str], list[str]]:
    conda_executable = os.environ.get("CONDA_EXE") or shutil.which("conda")
    if not conda_executable:
        return set(), ["cannot inspect installed Conda artifacts because conda is not available"]
    result = subprocess.run(
        [
            conda_executable,
            "list",
            "--prefix",
            sys.prefix,
            "--explicit",
            "--md5",
            "--no-pip",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        return set(), [f"conda explicit package inspection failed with exit code {result.returncode}: {result.stderr.strip()}"]
    urls = explicit_conda_urls(result.stdout.lstrip("\ufeff"))
    if not urls:
        return set(), ["conda explicit package inspection returned no artifacts"]
    return urls, []


def check_installed_profile(profile_name: str) -> list[str]:
    errors: list[str] = []
    if platform.python_implementation() != "CPython" or platform.python_version() != "3.12.13":
        errors.append(f"installed interpreter mismatch: expected CPython 3.12.13, got {platform.python_implementation()} {platform.python_version()}")

    explicit_text = (REPO_ROOT / "conda-win-64.lock").read_text(encoding="utf-8")
    expected_conda, explicit_errors = parse_explicit_conda_records(explicit_text)
    errors.extend(explicit_errors)
    pip_lock_name = "requirements-dev-windows.lock.txt" if profile_name == "dev" else "requirements-windows.lock.txt"
    pip_text = (REPO_ROOT / "backend" / pip_lock_name).read_text(encoding="utf-8")
    expected_pypi, pip_errors = parse_pip_lock(pip_text, f"{profile_name} pip lock")
    errors.extend(pip_errors)
    overlap = set(expected_conda) & set(expected_pypi)
    if overlap != CONDA_REPLACED_BY_PIP:
        errors.append(f"installed Conda-to-PyPI replacement expectations mismatch: expected {sorted(CONDA_REPLACED_BY_PIP)}, got {sorted(overlap)}")
    expected_final_conda = {name: record for name, record in expected_conda.items() if name not in CONDA_REPLACED_BY_PIP}

    expected_explicit_urls = explicit_conda_urls(explicit_text)
    installed_explicit_urls, installed_explicit_errors = _installed_explicit_conda_urls()
    errors.extend(installed_explicit_errors)
    if not installed_explicit_errors:
        missing_artifacts = expected_explicit_urls - installed_explicit_urls
        unexpected_artifacts = installed_explicit_urls - expected_explicit_urls
        if missing_artifacts:
            errors.append(f"installed Conda artifacts missing from explicit lock: {sorted(missing_artifacts)}")
        if unexpected_artifacts:
            errors.append(f"installed Conda artifacts not present in explicit lock: {sorted(unexpected_artifacts)}")

    installed_rows, installed_errors = _installed_conda_records()
    errors.extend(installed_errors)
    if installed_errors:
        return errors
    installed_conda: dict[str, dict[str, Any]] = {}
    installed_pypi: dict[str, dict[str, Any]] = {}
    for row in installed_rows:
        name = canonical_package_name(str(row.get("name", "")))
        owner = installed_pypi if row.get("channel") == "pypi" or row.get("platform") == "pypi" else installed_conda
        if name in owner:
            errors.append(f"installed package owner duplicates {name}")
        owner[name] = row

    for label, expected, installed in (
        ("Conda", expected_final_conda, installed_conda),
        ("PyPI", expected_pypi, installed_pypi),
    ):
        missing = set(expected) - set(installed)
        unexpected = set(installed) - set(expected)
        if missing:
            errors.append(f"installed {label} packages missing from profile {profile_name}: {sorted(missing)}")
        if unexpected:
            errors.append(f"installed {label} packages not present in profile {profile_name}: {sorted(unexpected)}")

    for name in set(expected_final_conda) & set(installed_conda):
        expected = expected_final_conda[name]
        installed = installed_conda[name]
        if installed.get("version") != expected["version"] or installed.get("build_string") != expected["build"]:
            errors.append(
                f"installed Conda package {name} mismatch: expected {expected['version']}-{expected['build']}, "
                f"got {installed.get('version')}-{installed.get('build_string')}"
            )
    for name in set(expected_pypi) & set(installed_pypi):
        expected_version = expected_pypi[name]["version"]
        installed_version = installed_pypi[name].get("version")
        if installed_version != expected_version:
            errors.append(f"installed PyPI package {name} mismatch: expected {expected_version}, got {installed_version}")

    visible_versions: dict[str, set[str]] = {}
    for distribution in importlib_metadata.distributions():
        distribution_name = distribution.metadata.get("Name")
        if not distribution_name:
            continue
        visible_versions.setdefault(canonical_package_name(distribution_name), set()).add(distribution.version)
    for name, record in expected_pypi.items():
        versions = visible_versions.get(name, set())
        if versions != {record["version"]}:
            errors.append(f"visible PyPI distribution {name} mismatch: expected {record['version']}, got {sorted(versions)}")
    for name in CONDA_VERSION_IDENTICAL_DISTRIBUTIONS:
        expected_version = expected_conda.get(name, {}).get("version")
        versions = visible_versions.get(name, set())
        if versions != {expected_version}:
            errors.append(f"visible Conda-owned distribution {name} mismatch: expected {expected_version}, got {sorted(versions)}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate ArchiveSystem dependency locks")
    parser.add_argument("--installed", action="store_true", help="also compare the active Conda environment exactly")
    parser.add_argument("--profile", choices=("runtime", "dev"), default="runtime")
    args = parser.parse_args(argv)
    errors = check_dependency_locks()
    if args.installed:
        errors.extend(check_installed_profile(args.profile))
    if errors:
        for error in errors:
            print(f"dependency lock check failed: {error}")
        return 1
    print("dependency lock check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
