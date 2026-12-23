"""Print a link that lets an account choose a new password: `./manage.py password-link <username>`.

It needs no session, only the computer Thrax runs on, so whoever manages the accounts can't be
locked out for good.
"""

import os
import sys
from datetime import UTC, datetime

from psycopg import OperationalError
from psycopg_pool import ConnectionPool, PoolTimeout

from thrax.accounts.accounts import NoSuchAccount, plain_username
from thrax.accounts.password_links import PasswordLinks


def main(arguments: list[str]) -> int:
    """Make the link and print it; answer 1 with the reason when it can't."""
    if len(arguments) != 1:
        print("Usage: ./manage.py password-link <username>", file=sys.stderr)
        return 2
    try:
        with ConnectionPool(os.environ["THRAX_ACCOUNTS_DATABASE_URL"], timeout=10) as pool:
            token = PasswordLinks(pool).make(plain_username(arguments[0]), datetime.now(UTC))
    except NoSuchAccount as problem:
        print(problem, file=sys.stderr)
        return 1
    except PoolTimeout, OperationalError:
        print("The accounts can't be read. Start Thrax with ./manage.py up.", file=sys.stderr)
        return 1
    print("It works once, for 7 days. It signs the account out everywhere when it is used.")
    print(f"{os.environ.get('THRAX_ADDRESS', 'http://localhost:8080')}/link#{token}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
