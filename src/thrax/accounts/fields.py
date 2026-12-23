"""What someone types into a form: bounded, checked, and refused by the field it stands in."""

from typing import Annotated, NoReturn

from fastapi import HTTPException
from pydantic import Field

from thrax.accounts.accounts import plain_username, username_problem
from thrax.accounts.passwords import password_problem

LONGEST_NAME = 80

type Typed = Annotated[str, Field(max_length=1000)]
"""What someone typed into a field, bounded before anything is done with it."""


def refuse_field(field: str, problem: str) -> NoReturn:
    """Answer that `field` won't do, and why."""
    raise HTTPException(422, {"field": field, "problem": problem})


def checked_name(typed: str) -> str:
    """Return a person's name as it is kept, or refuse it."""
    name = typed.strip()
    if not name:
        refuse_field("name", "Enter your name.")
    if len(name) > LONGEST_NAME:
        refuse_field("name", f"Use at most {LONGEST_NAME} characters.")
    return name


def checked_new_password(password: str, username: str) -> str:
    """Return a new password for `username`, or refuse it."""
    if problem := password_problem(password, username):
        refuse_field("password", problem)
    return password


def checked_new_account(name: str, username: str, password: str) -> tuple[str, str]:
    """Return a new account's name and username as they are kept, or refuse the first bad field."""
    kept_name, kept_username = checked_name(name), plain_username(username)
    if problem := username_problem(kept_username):
        refuse_field("username", problem)
    checked_new_password(password, kept_username)
    return kept_name, kept_username
