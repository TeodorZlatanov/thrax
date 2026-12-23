"""Give an account its roles: `./manage.py set-roles <username> [operator] [instructor]`.

It needs no session, only the computer Thrax runs on. With no role named, the account is left a
Viewer.
"""

import os
import sys
from datetime import UTC, datetime

from psycopg import OperationalError
from psycopg_pool import ConnectionPool, PoolTimeout

from thrax.accounts.accounts import Accounts, NoSuchAccount, plain_username
from thrax.accounts.rules import Role

HOLDABLE = {Role.OPERATOR.value: Role.OPERATOR, Role.INSTRUCTOR.value: Role.INSTRUCTOR}


def main(arguments: list[str]) -> int:
    """Set the roles; answer 1 with the reason when they can't be."""
    username, *named = arguments or [""]
    if not username or any(each not in HOLDABLE for each in named):
        print("Usage: ./manage.py set-roles <username> [operator] [instructor]", file=sys.stderr)
        return 2
    roles = frozenset(HOLDABLE[each] for each in named)
    try:
        with ConnectionPool(os.environ["THRAX_ACCOUNTS_DATABASE_URL"], timeout=10) as pool:
            Accounts(pool).set_roles(plain_username(username), roles, datetime.now(UTC))
    except NoSuchAccount as problem:
        print(problem, file=sys.stderr)
        return 1
    except PoolTimeout, OperationalError:
        print("The accounts can't be read. Start Thrax with ./manage.py up.", file=sys.stderr)
        return 1
    held = ", ".join(
        ["Viewer", *(role.capitalize() for role in HOLDABLE.values() if role in roles)]
    )
    print(f"{plain_username(username)}: {held}, from the next request on.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
