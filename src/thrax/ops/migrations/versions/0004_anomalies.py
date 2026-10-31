"""Anomalies: each one, its state changes, its saved Telemetry views and its links.

Revision ID: 0004
Revises: 0003
Create Date: 2026-10-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = ("anomaly", "anomaly_change", "anomaly_view", "anomaly_link")


def upgrade() -> None:
    """Create the Anomalies, make the database refuse deletes, and allow the anomaly kind."""
    op.execute("CREATE SEQUENCE anomaly_number")
    op.create_table(
        "anomaly",
        sa.Column(
            "number",
            sa.Integer,
            primary_key=True,
            server_default=sa.text("nextval('anomaly_number')"),
        ),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("description", sa.Text, nullable=False, server_default=""),
        sa.Column("state", sa.Text, nullable=False),
        sa.Column("resolution", sa.Text),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("length(title) > 0", name="anomaly_has_a_title"),
        sa.CheckConstraint("state IN ('OPEN', 'INVESTIGATING', 'CLOSED')", name="anomaly_state"),
        sa.CheckConstraint(
            "(state = 'CLOSED') = (resolution IS NOT NULL)", name="anomaly_closed_has_resolution"
        ),
    )
    op.create_table(
        "anomaly_change",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("anomaly_number", sa.Integer, sa.ForeignKey("anomaly.number"), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.Text, nullable=False),
        sa.Column("resolution", sa.Text),
    )
    op.create_table(
        "anomaly_view",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("anomaly_number", sa.Integer, sa.ForeignKey("anomaly.number"), nullable=False),
        sa.Column("parameter", sa.Text, nullable=False),
        sa.Column("start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint('"end" > start', name="anomaly_view_ends_after_it_starts"),
    )
    op.create_table(
        "anomaly_link",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("anomaly_number", sa.Integer, sa.ForeignKey("anomaly.number"), nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("target", sa.Text, nullable=False),
        # The label as it read when linked, so the link reads right after its alarm is gone.
        sa.Column("label", sa.Text, nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('alarm', 'entry', 'run')", name="anomaly_link_kind"),
        sa.UniqueConstraint("anomaly_number", "kind", "target", name="anomaly_link_once"),
    )
    # An Anomaly is evidence: nothing about one is ever deleted through Thrax.
    op.execute(
        """
        CREATE FUNCTION anomaly_record_is_kept() RETURNS trigger AS $$
        BEGIN
          RAISE EXCEPTION 'Anomalies are never deleted';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    for table in _TABLES:
        op.execute(
            f"""
            CREATE TRIGGER {table}_kept
            BEFORE DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION anomaly_record_is_kept()
            """
        )
    op.drop_constraint("logbook_kind", "logbook_entry", type_="check")
    op.create_check_constraint(
        "logbook_kind",
        "logbook_entry",
        "kind IN ('pass', 'command', 'mode', 'alarm', 'procedure', 'anomaly', 'note')",
    )


def downgrade() -> None:
    """Drop the Anomalies; refusing the anomaly kind again fails while any anomaly entry exists."""
    op.drop_constraint("logbook_kind", "logbook_entry", type_="check")
    op.create_check_constraint(
        "logbook_kind",
        "logbook_entry",
        "kind IN ('pass', 'command', 'mode', 'alarm', 'procedure', 'note')",
    )
    for table in reversed(_TABLES):
        op.execute(f"DROP TRIGGER {table}_kept ON {table}")
    op.execute("DROP FUNCTION anomaly_record_is_kept()")
    for table in reversed(_TABLES):
        op.drop_table(table)
    op.execute("DROP SEQUENCE anomaly_number")
