"""
Studify – SQLite Hot Backup CLI

Creates a timestamped, consistent backup copy of studify.db inside backups/.
Usage:
    python scripts/backup_db.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.backend_configuration_defaults import BASE_DIR, DB_PATH
from backend.security_validation import backup_sqlite_db


def main() -> None:
    if not os.path.exists(DB_PATH):
        print(f"No database found at {DB_PATH}")
        sys.exit(1)
    backup_dir = os.path.join(BASE_DIR, "backups")
    dest = backup_sqlite_db(DB_PATH, backup_dir)
    print(f"Backup created successfully: {dest}")


if __name__ == "__main__":
    main()