"""跨线程/进程的操作锁、预测缓存和持久化 AI 次数保护。"""

from __future__ import annotations

import json
from .database import connection, read_state, save_state, claim_attempt, finish_attempt
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable

from .data import draws_fingerprint
from .journal import PredictionJournal


class OperationBusy(RuntimeError):
    """已有更新、生成或人工操作执行中。"""


class GenerationBlocked(RuntimeError):
    """本期已尝试，需人工确认；重启不会重置额度。"""


@contextmanager
def operation_lock(runtime_dir: Path):
    """Session lock releases on disconnect; network calls hold no SQL transaction."""
    import hashlib, os
    key = int.from_bytes(hashlib.sha256((os.environ.get("DLT_DATABASE_SCHEMA","public")+":dlt:operations").encode()).digest()[:8],"big",signed=True)
    with connection(autocommit=True) as db:
        if not db.execute("SELECT pg_try_advisory_lock(%s) AS acquired", (key,)).fetchone()["acquired"]:
            raise OperationBusy("已有任务正在执行，请稍后查看状态")
        try:
            yield
        finally:
            db.execute("SELECT pg_advisory_unlock(%s)", (key,))


def cached_prediction(runtime_dir: Path, draws: list[dict[str, Any]], profile: str) -> dict[str, Any] | None:
    value = read_state(runtime_dir / "latest_prediction.json")
    if (value.get("based_on_issue") == draws[0]["issue"]
            and value.get("generation_profile") == profile
            and value.get("data_fingerprint") == draws_fingerprint(draws)
            and value.get("ai", {}).get("status") != "fallback"):
        return value
    return None


class PredictionStore:
    """每个基准开奖期自动最多一次，总共三次；其余只能管理员显式确认。"""

    MAX_ATTEMPTS = 3

    def __init__(self, runtime_dir: Path, predict: Callable, profile: str):
        self.runtime_dir = runtime_dir
        self.predict = predict
        self.profile = profile

    def generate(self, draws, *, manual_retry=False, locked=False):
        if not locked:
            with operation_lock(self.runtime_dir):
                return self.generate(draws, manual_retry=manual_retry, locked=True)
        cached = cached_prediction(self.runtime_dir, draws, self.profile)
        if cached is not None:
            PredictionJournal(self.runtime_dir).record(cached, origin="cache_import", known_draws=draws)
            return cached
        issue = draws[0]["issue"]
        token = claim_attempt(issue, manual_retry=manual_retry, now=time.time())
        try:
            prediction = self.predict(draws)
            prediction["based_on_issue"] = draws[0]["issue"]
            prediction["generation_profile"] = self.profile
            prediction["data_fingerprint"] = draws_fingerprint(draws)
            prediction["journal_id"] = PredictionJournal(self.runtime_dir).record(prediction, known_draws=draws)
            save_state(self.runtime_dir / "latest_prediction.json", prediction)
        except Exception:
            finish_attempt(issue, token, "failed")
            raise
        finish_attempt(issue, token, "success")
        return prediction
