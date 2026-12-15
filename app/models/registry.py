"""Alembic 从这里读取所有业务模块的表结构，无需加载 HTTP 路由。"""

from app.models import Base

# 在这里显式导入各模块的 models，让 SQLAlchemy 注册相应的表。
target_metadata = Base.metadata
