"""${message}"""

import sqlalchemy as sa
from alembic import op
${imports if imports else ""}

revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}
branch_labels = ${repr(branch_labels)}
depends_on = ${repr(depends_on)}


def upgrade() -> None:
    """应用本次结构变更。"""
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    """撤销本次结构变更。"""
    ${downgrades if downgrades else "pass"}
