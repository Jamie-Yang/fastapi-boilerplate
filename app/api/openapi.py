from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import validation_error_response_definition

from app.schemas.common import ValidationErrorResponse


class Application(FastAPI):
    """沿用 FastAPI 的路由参数判断和 OpenAPI 缓存。"""

    def openapi(self) -> dict[str, Any]:
        """只替换框架生成的默认校验模型，保留路由显式声明的响应。"""
        schema = super().openapi()
        models = schema.get("components", {}).get("schemas", {})
        if models.get("HTTPValidationError") == validation_error_response_definition:
            response = ValidationErrorResponse.model_json_schema(
                mode="serialization",
                ref_template="#/components/schemas/HTTPValidationError_{model}",
            )
            # 将 Pydantic 嵌套模型注册到 OpenAPI，避免与业务模型重名。
            for name, model in response.pop("$defs", {}).items():
                models[f"HTTPValidationError_{name}"] = model
            models["HTTPValidationError"] = response
        return schema
