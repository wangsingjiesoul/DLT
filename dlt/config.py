"""Environment and CLI settings shared by the server and maintenance scripts."""

import os
from pathlib import Path

from .ai import AIConfigError

ROOT = Path(__file__).resolve().parents[1]


def load_env_file(path: Path = ROOT / ".env") -> None:
    """读取简单 KEY=VALUE 配置；已有系统环境变量优先。"""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key.replace("_", "").isalnum():
            os.environ.setdefault(key, value)


def env_flag(name: str, default: bool = False) -> bool:
    """把环境变量中的 true/false 文本转换成 Python 布尔值。"""
    raw_value = os.getenv(name)
    if raw_value is None or not raw_value.strip():
        return default
    value = raw_value.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise AIConfigError(f"{name} 必须填写 true 或 false")


def parse_port(value: str | int) -> int:
    """CLI 与离线体检共用端口校验，延迟到所选命令解析时执行。"""
    try:
        port = int(value)
    except (ValueError, TypeError) as exc:
        raise ValueError("DLT_PORT 必须是 1 到 65535 的整数") from exc
    if not 1 <= port <= 65535:
        raise ValueError("DLT_PORT 必须是 1 到 65535 的整数")
    return port


def log_level() -> str:
    value = os.getenv("LOG_LEVEL", "INFO").strip().upper()
    if value not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise ValueError("LOG_LEVEL 必须是 DEBUG/INFO/WARNING/ERROR/CRITICAL")
    return value
