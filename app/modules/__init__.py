"""按业务领域或独立功能组织子包，模块间通过公开服务协作。

路由在 app.api.router 统一挂载，ORM 模型在 app.models.registry 显式导入。
"""
