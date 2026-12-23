"""Run the accounts service: `python -m thrax.accounts`."""

from thrax.serve import serve

serve("thrax.accounts.app:app", port=8006)
