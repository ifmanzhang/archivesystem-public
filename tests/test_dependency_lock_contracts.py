from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest import mock

from scripts import check_dependency_locks as locks


REPO_ROOT = Path(__file__).resolve().parents[1]


class DependencyLockContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.metadata = json.loads((REPO_ROOT / "config" / "dependency-locks.json").read_text(encoding="utf-8"))
        cls.environment_text = (REPO_ROOT / "environment.yml").read_text(encoding="utf-8")
        cls.unified_text = (REPO_ROOT / "conda-lock.yml").read_text(encoding="utf-8")
        cls.explicit_text = (REPO_ROOT / "conda-win-64.lock").read_text(encoding="utf-8")
        cls.runtime_text = (REPO_ROOT / "backend" / "requirements-windows.lock.txt").read_text(encoding="utf-8")
        cls.dev_text = (REPO_ROOT / "backend" / "requirements-dev-windows.lock.txt").read_text(encoding="utf-8")
        cls.conda_packages, cls.conda_errors = locks.parse_unified_conda_lock(cls.unified_text)
        cls.explicit_records, cls.explicit_errors = locks.parse_explicit_conda_records(cls.explicit_text)
        cls.runtime_packages, cls.runtime_errors = locks.parse_pip_lock(cls.runtime_text, "runtime")
        cls.dev_packages, cls.dev_errors = locks.parse_pip_lock(cls.dev_text, "dev")

    def test_live_dependency_lock_inventory_passes_the_checker(self) -> None:
        self.assertEqual([], locks.check_dependency_locks())

    def test_metadata_fixes_one_windows_cpython_target_and_generator_versions(self) -> None:
        self.assertEqual(1, self.metadata["schema_version"])
        self.assertEqual(locks.TARGET, self.metadata["target"])
        self.assertEqual(
            locks.GENERATORS,
            {name: details["version"] for name, details in self.metadata["generators"].items()},
        )
        self.assertEqual(locks.SOURCE_PATHS, set(self.metadata["sources"]))
        self.assertEqual(locks.LOCK_PATHS, set(self.metadata["locks"]))
        for inventory_name in ("sources", "locks"):
            for relative_path, expected_hash in self.metadata[inventory_name].items():
                with self.subTest(inventory=inventory_name, path=relative_path):
                    self.assertEqual(
                        expected_hash,
                        locks.file_sha256(REPO_ROOT / relative_path),
                    )

    def test_conda_source_and_locks_have_exact_runtime_ownership(self) -> None:
        self.assertEqual(
            locks.CONDA_RUNTIME_OWNERS,
            locks.conda_direct_names(self.environment_text),
        )
        self.assertEqual([], self.conda_errors)
        self.assertEqual([], self.explicit_errors)
        self.assertEqual(set(self.conda_packages), set(self.explicit_records))
        self.assertEqual(
            [],
            locks.compare_conda_records(self.conda_packages, self.explicit_records),
        )
        for name, record in self.explicit_records.items():
            with self.subTest(package=name):
                self.assertEqual(record["version"], self.conda_packages[name]["version"])
                self.assertEqual(record["build"], self.conda_packages[name]["build"])
                self.assertEqual(record["url"], self.conda_packages[name]["url"])
                self.assertEqual(record["md5"], self.conda_packages[name]["md5"])
        self.assertEqual("3.12.13", self.conda_packages["python"]["version"])
        self.assertEqual("81.0.0", self.conda_packages["setuptools"]["version"])
        self.assertEqual("26.2", self.conda_packages["packaging"]["version"])
        self.assertEqual("2025c", self.conda_packages["tzdata"]["version"])
        self.assertNotRegex(self.explicit_text, r"/(?:linux|osx)-")

    def test_pip_locks_are_complete_exact_hashed_and_disjoint_from_conda(self) -> None:
        self.assertEqual([], self.runtime_errors)
        self.assertEqual([], self.dev_errors)
        self.assertGreaterEqual(len(self.runtime_packages), 60)
        self.assertEqual(set(self.runtime_packages) | locks.DEV_ONLY_PACKAGES, set(self.dev_packages))
        self.assertEqual(locks.CONDA_REPLACED_BY_PIP, set(self.conda_packages) & set(self.runtime_packages))
        self.assertEqual(locks.CONDA_REPLACED_BY_PIP, set(self.conda_packages) & set(self.dev_packages))
        self.assertEqual("2025.3", self.runtime_packages["tzdata"]["version"])
        for label, packages in (
            ("runtime", self.runtime_packages),
            ("dev", self.dev_packages),
        ):
            for name, record in packages.items():
                with self.subTest(profile=label, package=name):
                    self.assertTrue(record["version"])
                    self.assertTrue(record["hashes"])
                    self.assertTrue(all(len(value) == 64 for value in record["hashes"]))
            for name, version in locks.CUDA_PACKAGES.items():
                self.assertEqual(version, packages[name]["version"])

    def test_static_parsers_reject_platform_and_hash_drift(self) -> None:
        foreign_source = self.environment_text.replace("  - ffmpeg", "  - fastapi=0.115.6\n  - ffmpeg", 1)
        self.assertNotEqual(
            locks.CONDA_RUNTIME_OWNERS,
            locks.conda_direct_names(foreign_source),
        )

        foreign_platform = self.explicit_text.replace("# platform: win-64", "# platform: linux-64", 1)
        self.assertTrue(locks.validate_explicit_conda_lock(foreign_platform))

        first_name = next(iter(self.explicit_records))
        first_record = self.explicit_records[first_name]
        tampered_records = {name: dict(record) for name, record in self.explicit_records.items()}
        tampered_records[first_name]["build"] = first_record["build"] + "_tampered"
        self.assertTrue(locks.compare_conda_records(self.conda_packages, tampered_records))

        tampered_records = {name: dict(record) for name, record in self.explicit_records.items()}
        tampered_records[first_name]["md5"] = "0" * 32
        self.assertTrue(locks.compare_conda_records(self.conda_packages, tampered_records))

        first_explicit_url = next(iter(locks.explicit_conda_urls(self.explicit_text)))
        malformed_explicit = self.explicit_text.replace(
            first_explicit_url,
            first_explicit_url.rsplit("#", 1)[0] + "#" + "0" * 40,
            1,
        )
        self.assertTrue(locks.validate_explicit_conda_lock(malformed_explicit))

        first_hash = locks.HASH_RE.search(self.runtime_text)
        self.assertIsNotNone(first_hash)
        assert first_hash is not None
        malformed = self.runtime_text.replace(first_hash.group(0), "--hash=sha256:bad", 1)
        _, errors = locks.parse_pip_lock(malformed, "mutated runtime")
        self.assertTrue(any("hash" in error for error in errors))

    def test_installed_profile_checks_owner_records_and_visible_distributions(self) -> None:
        expected_conda = self.explicit_records
        for profile, expected_pypi in (
            ("runtime", self.runtime_packages),
            ("dev", self.dev_packages),
        ):
            installed = [
                {
                    "name": name,
                    "version": record["version"],
                    "build_string": record["build"],
                    "channel": "conda-forge",
                    "platform": "noarch",
                }
                for name, record in expected_conda.items()
                if name not in locks.CONDA_REPLACED_BY_PIP
            ]
            installed.extend(
                {
                    "name": name,
                    "version": record["version"],
                    "build_string": "pypi_0",
                    "channel": "pypi",
                    "platform": "pypi",
                }
                for name, record in expected_pypi.items()
            )
            distributions = [SimpleNamespace(metadata={"Name": name}, version=record["version"]) for name, record in expected_pypi.items()]
            distributions.extend(
                SimpleNamespace(
                    metadata={"Name": name},
                    version=expected_conda[name]["version"],
                )
                for name in locks.CONDA_VERSION_IDENTICAL_DISTRIBUTIONS
            )
            with (
                self.subTest(profile=profile),
                mock.patch.object(locks, "_installed_conda_records", return_value=(installed, [])),
                mock.patch.object(
                    locks,
                    "_installed_explicit_conda_urls",
                    return_value=(locks.explicit_conda_urls(self.explicit_text), []),
                ),
                mock.patch.object(locks.importlib_metadata, "distributions", return_value=distributions),
                mock.patch.object(locks.platform, "python_implementation", return_value="CPython"),
                mock.patch.object(locks.platform, "python_version", return_value="3.12.13"),
            ):
                self.assertEqual([], locks.check_installed_profile(profile))

            explicit_without_tzdata = {url for url in locks.explicit_conda_urls(self.explicit_text) if "/tzdata-" not in url}
            with (
                self.subTest(profile=f"{profile}-missing-conda-tzdata"),
                mock.patch.object(locks, "_installed_conda_records", return_value=(installed, [])),
                mock.patch.object(
                    locks,
                    "_installed_explicit_conda_urls",
                    return_value=(explicit_without_tzdata, []),
                ),
                mock.patch.object(locks.importlib_metadata, "distributions", return_value=distributions),
                mock.patch.object(locks.platform, "python_implementation", return_value="CPython"),
                mock.patch.object(locks.platform, "python_version", return_value="3.12.13"),
            ):
                errors = locks.check_installed_profile(profile)
                self.assertTrue(any("tzdata" in error and "missing" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
