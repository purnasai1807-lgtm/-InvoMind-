"""
CLI script to create a platform Super Admin user securely without hardcoding passwords.

Run from `backend/`:
    .\\.venv\\Scripts\\python.exe scripts\\create_super_admin.py --email admin@example.com --full-name "Platform Admin"
"""

import argparse
import getpass
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.security import hash_password, validate_password_strength
from app.db.models.user import User
from app.db.seed import seed_roles_and_permissions
from app.db.session import SessionLocal
from app.repositories.user_repository import UserRepository


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a platform Super Admin account.")
    parser.add_argument("--email", required=True, help="Super Admin email address")
    parser.add_argument("--full-name", required=True, help="Full display name")
    parser.add_argument(
        "--password",
        required=False,
        help="Optional password (if omitted, prompts securely without echoing)",
    )
    args = parser.parse_args()

    password = args.password or getpass.getpass("Enter Super Admin password: ")
    pw_errors = validate_password_strength(password)
    if pw_errors:
        print("Password does not meet security requirements:")
        for err in pw_errors:
            print(f"  - {err}")
        sys.exit(1)

    with SessionLocal() as db:
        repo = UserRepository(db)
        if repo.get_role_by_name("super_admin") is None:
            seed_roles_and_permissions(db)

        normalized_email = args.email.strip().lower()
        if repo.get_by_email(normalized_email) is not None:
            print(f"A user with email '{normalized_email}' already exists.")
            sys.exit(1)

        role = repo.get_role_by_name("super_admin")
        assert role is not None

        admin = User(
            organization_id=None,
            role_id=role.id,
            email=normalized_email,
            full_name=args.full_name.strip(),
            password_hash=hash_password(password),
            is_active=True,
            is_verified=True,
        )
        repo.create(admin)
        db.commit()
        print(f"Super Admin created: id={admin.id}, email={admin.email}")


if __name__ == "__main__":
    main()
