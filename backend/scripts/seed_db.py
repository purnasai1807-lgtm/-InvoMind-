"""
CLI script to seed initial RBAC roles and permissions into the configured database.

Run from `backend/`:
    .\\.venv\\Scripts\\python.exe scripts\\seed_db.py
"""

from pathlib import Path
import sys

# Ensure `backend/` is importable even if executed directly as `python scripts/seed_db.py`.
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db.seed import seed_roles_and_permissions
from app.db.session import SessionLocal


def main() -> None:
    with SessionLocal() as db:
        result = seed_roles_and_permissions(db)
        print(
            f"Seed complete: {result['roles_created']} role(s) created, "
            f"{result['permissions_created']} permission(s) created."
        )


if __name__ == "__main__":
    main()
