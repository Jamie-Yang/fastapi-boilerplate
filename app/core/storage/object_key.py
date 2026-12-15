import re
from uuid import uuid4


def validate_object_key(key: str) -> None:
    """对象键必须是相对路径，禁止空路径段、反斜杠和目录跳转。"""
    if "\\" in key or any(part in {"", ".", ".."} for part in key.split("/")):
        raise ValueError("请提供有效的相对对象键")


def generate_object_key(directory: str = "", *, suffix: str = "") -> str:
    """在业务目录下生成 UUID 相对键，可指定 .pdf 或 .tar.gz 等扩展名。"""
    if suffix and not re.fullmatch(r"(?:\.[a-zA-Z0-9]+)+", suffix):
        raise ValueError("文件扩展名应以点开头，每段只能包含字母和数字")
    filename = f"{uuid4().hex}{suffix}"
    key = f"{directory}/{filename}" if directory else filename
    validate_object_key(key)
    return key
