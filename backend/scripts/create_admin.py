"""Create (or reset the password of) an admin account – FR-AUTH-13, SDD §22.3 step 2.

Usage (from the backend folder, with .env configured):
    python -m scripts.create_admin --name "Admin One" --mobile 03001112233
The password is prompted for and never echoed or logged.
"""
from __future__ import annotations

import argparse
import getpass
import sys

from sqlalchemy.exc import OperationalError

from app.core.errors import FieldError
from app.core.security import BcryptHasher
from app.domain import validators as v
from app.domain.entities import User
from app.domain.enums import Role
from app.repositories.sql.database import get_session_factory
from app.repositories.sql.repos import SqlUnitOfWork


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a SafarSaathi admin account")
    parser.add_argument("--name", required=True)
    parser.add_argument("--mobile", required=True)
    args = parser.parse_args()

    errors: list[FieldError] = []
    name = v.check_full_name(args.name, errors)
    mobile = v.check_mobile(args.mobile, errors)
    password = getpass.getpass("Admin password (min 8, letters and digits): ")
    v.check_password(password, errors)
    if password != getpass.getpass("Repeat password: "):
        errors.append(FieldError("password", "Passwords do not match"))
    if errors:
        for e in errors:
            print(f"  {e.field}: {e.message}", file=sys.stderr)
        return 1

    uow = SqlUnitOfWork(get_session_factory()())
    try:
        try:
            existing = uow.users.get_by_mobile(mobile)
        except OperationalError as exc:
            reason = str(exc.orig).splitlines()[0] if exc.orig else str(exc)
            print("Could not connect to the database. Check DATABASE_URL in backend/.env "
                  "(password, host, database name) and that PostgreSQL is running.\n"
                  f"  Details: {reason}", file=sys.stderr)
            return 1
        hasher = BcryptHasher()
        if existing:
            roles = uow.users.roles_of(existing.id)
            if Role.ADMIN not in roles:
                print("That mobile number belongs to a rider/driver account; admin accounts must be separate "
                      "(FR-ROL-06).", file=sys.stderr)
                return 1
            existing.password_hash = hasher.hash(password)
            uow.users.update(existing)
            uow.commit()
            print(f"Password reset for admin {existing.full_name} ({mobile}).")
            return 0
        user = User(full_name=name, mobile_number=mobile, password_hash=hasher.hash(password))
        uow.users.add(user)
        uow.users.add_role(user.id, Role.ADMIN)
        uow.commit()
        print(f"Admin created: {name} ({mobile}).")
        return 0
    finally:
        uow.close()


if __name__ == "__main__":
    raise SystemExit(main())
