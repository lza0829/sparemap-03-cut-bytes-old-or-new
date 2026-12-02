from __future__ import annotations
import os
from pathlib import Path

PROJECT_NAME = "备块楔"
_DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "sparemap.db"


def db_path() -> Path:
    """每次连接动态解析，保证测试用例可以用 SPAREMAP_DB 隔离库。"""
    path = Path(os.environ.get("SPAREMAP_DB", str(_DEFAULT_DB)))
    path.parent.mkdir(parents=True, exist_ok=True)
    return path
