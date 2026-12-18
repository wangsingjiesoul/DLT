"""按基准开奖期号保存首次获取时刻，保证起卦和重试可复算。"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from .data import ISSUE_RE
from .database import read_state, save_state


LEDGER_VERSION = 1
SHANGHAI = timezone(timedelta(hours=8))


class DivinationTimeError(RuntimeError):
    """起卦时刻账本损坏或结构不可信。"""


def _normalize_time(value: str | None, clock: Callable[[], datetime]) -> str:
    if value is None:
        parsed = clock()
    else:
        if not isinstance(value, str):
            raise ValueError("起卦时刻必须是 ISO 文本")
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("起卦时刻不是有效 ISO 时间") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("起卦时刻必须包含时区")
    return parsed.astimezone(SHANGHAI).replace(microsecond=0).isoformat(timespec="seconds")


def read_divination_times(runtime_dir: str | Path) -> dict[str, Any]:
    path = Path(runtime_dir) / "divination_times.json"
    return read_state(path)


def record_divination_time(
    runtime_dir: str | Path,
    issue: str,
    *,
    source: str,
    acquired_at: str | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(SHANGHAI),
) -> str:
    """首次记录后保持不变；普通重试和服务重启不得改写同一期时刻。"""
    if not isinstance(issue, str) or not ISSUE_RE.fullmatch(issue):
        raise ValueError("起卦基准期号必须是 5 位数字")
    if not isinstance(source, str) or not source.strip():
        raise ValueError("起卦时刻来源不能为空")
    runtime_path = Path(runtime_dir)
    state = read_divination_times(runtime_path)
    existing = state["issues"].get(issue)
    if existing is not None:
        return existing["acquired_at"]
    normalized = _normalize_time(acquired_at, clock)
    state["issues"][issue] = {"acquired_at": normalized, "source": source.strip()[:40]}
    # 期号按字符串可保持同一年内顺序；只留最近 300 条，足够审计且避免状态无限增长。
    state["issues"] = dict(sorted(state["issues"].items())[-300:])
    save_state(runtime_path / "divination_times.json", state)
    return normalized


def resolve_divination_time(
    runtime_dir: str | Path,
    issue: str,
    *,
    acquired_at: str | None = None,
) -> str:
    """读取已有时刻；旧部署缺失时在首次生成中补记当前北京时间。"""
    state = read_divination_times(runtime_dir)
    existing = state["issues"].get(issue)
    if existing is not None:
        return existing["acquired_at"]
    return record_divination_time(
        runtime_dir,
        issue,
        source="generation-fallback",
        acquired_at=acquired_at,
    )
