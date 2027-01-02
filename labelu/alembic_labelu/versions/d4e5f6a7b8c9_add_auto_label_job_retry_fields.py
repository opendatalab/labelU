"""add auto_label_job retry fields

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-04-21 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "d4e5f6a7b8c9"
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if "auto_label_job" not in inspector.get_table_names():
        return

    existing = {col["name"] for col in inspector.get_columns("auto_label_job")}
    if "overwrite" not in existing:
        op.add_column(
            "auto_label_job",
            sa.Column("overwrite", sa.Boolean(), nullable=True, server_default=sa.false()),
        )
    if "sample_ids" not in existing:
        op.add_column(
            "auto_label_job",
            sa.Column("sample_ids", sa.Text(), nullable=True),
        )
    if "failed_sample_ids" not in existing:
        op.add_column(
            "auto_label_job",
            sa.Column("failed_sample_ids", sa.Text(), nullable=True),
        )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if "auto_label_job" not in inspector.get_table_names():
        return

    existing = {col["name"] for col in inspector.get_columns("auto_label_job")}
    for col_name in ("failed_sample_ids", "sample_ids", "overwrite"):
        if col_name in existing:
            op.drop_column("auto_label_job", col_name)
