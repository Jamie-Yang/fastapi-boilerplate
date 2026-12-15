"""在这里导入各业务模型，让 Alembic 能从 Base.metadata 读取完整表结构。"""

from app.core.storage.mysql import Base as Base
