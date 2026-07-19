"""Promote a user to admin (is_maintainer=1) in the local SQLite database.

Usage:
  python scripts/promote_admin.py jianbo.zhao
  python scripts/promote_admin.py user@example.com --db backend/data/agents.db
"""

import argparse
import sqlite3
import sys
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Promote a user (by username or email) to admin in SQLite"
    )
    parser.add_argument(
        "identifier",
        help="Username or email of the user to promote",
    )
    parser.add_argument(
        "--db",
        default="backend/data/agents.db",
        help="Path to SQLite DB (default: backend/data/agents.db)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    db_path = Path(args.db)

    if not db_path.exists():
        print(f"ERROR: Database not found: {db_path}")
        return 2

    con = sqlite3.connect(str(db_path))
    cur = con.cursor()

    row = cur.execute(
        "SELECT id, email, username, is_maintainer FROM users WHERE username = ? OR email = ? LIMIT 1",
        (args.identifier, args.identifier),
    ).fetchone()

    if not row:
        print(f"ERROR: User not found for identifier: {args.identifier}")
        con.close()
        return 3

    user_id, email, username, is_maintainer = row
    if is_maintainer == 1:
        print(f"OK: Already admin -> username={username} email={email}")
        con.close()
        return 0

    cur.execute("UPDATE users SET is_maintainer = 1 WHERE id = ?", (user_id,))
    con.commit()

    updated = cur.execute(
        "SELECT email, username, is_maintainer FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    con.close()

    print(
        "OK: Promoted to admin -> "
        f"username={updated[1]} email={updated[0]} is_maintainer={updated[2]}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
