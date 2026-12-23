from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.infrastructure.sqlite.database import connect_database  # noqa: E402
from backend.app.infrastructure.sqlite.legacy_job_rollback import restore_legacy_job_tables  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Recreate legacy scan-job tables from the canonical runtime")
    parser.add_argument("database", type=Path, help="Path to archive.db; the backend must be stopped")
    parser.add_argument("--yes", action="store_true", help="Confirm the offline compatibility rollback")
    args = parser.parse_args()
    if not args.yes:
        parser.error("pass --yes after stopping the backend and backing up the database")
    database = args.database.expanduser().resolve()
    if not database.is_file():
        parser.error(f"database does not exist: {database}")
    conn = connect_database(database)
    try:
        result = restore_legacy_job_tables(conn)
    finally:
        conn.close()
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
