"""一次完整自动化周期：更新、预测、保存、按期号去重通知。"""

from __future__ import annotations

import json
from pathlib import Path
import threading
from typing import Any, Callable

from .data import draws_fingerprint, load_draws
from .database import save_state
from .predictor import generate_prediction
from .predictor import prediction_profile
from .runtime import GenerationBlocked, OperationBusy, PredictionStore, cached_prediction, operation_lock, read_state
from .updater import update_data
from .updater import add_manual_draw
from .journal import PredictionJournal
from .divination_time import record_divination_time


class AutomationRunner:
    """把更新、预测、保存和通知串成一次可重试的业务流程。"""

    def __init__(
        self,
        *,
        data_path: str | Path,
        runtime_dir: str | Path,
        update_func: Callable[..., Any] = update_data,
        predict_func: Callable[[list[dict[str, Any]]], dict[str, Any]] = generate_prediction,
        notifier: Any | None = None,
        notifiers: list[Any] | None = None,
        load_func: Callable[[str | Path], list[dict[str, Any]]] = load_draws,
        profile: str | None = None,
    ) -> None:
        """依赖都可替换，既方便测试，也允许主程序注入带 AI 的预测函数。"""
        if notifier is not None and notifiers is not None:
            raise ValueError("notifier 和 notifiers 不能同时配置")
        self.data_path = Path(data_path)
        self.runtime_dir = Path(runtime_dir)
        self.prediction_path = self.runtime_dir / "latest_prediction.json"
        self.state_path = self.runtime_dir / "automation_state.json"
        self.update_func = update_func
        self.predict_func = predict_func
        self.notifiers = list(notifiers) if notifiers is not None else ([notifier] if notifier is not None else [])
        self.load_func = load_func
        self.profile = profile or prediction_profile()
        self.store = PredictionStore(self.runtime_dir, predict_func, self.profile)
        self.status_path = self.runtime_dir / "service_state.json"
        self._delivery_attempted = set()
        self._sent_now = []
        self.restarting = threading.Event()

    @staticmethod
    def _notifier_id(notifier: Any, index: int) -> str:
        """给通知渠道一个稳定名称，用于记录哪个渠道已经成功。"""
        value = getattr(notifier, "notification_id", None)
        return str(value) if value else f"{notifier.__class__.__name__}:{index}"

    @staticmethod
    def _save_delivery_state(state: dict[str, Any], target_issue: str, sent_ids: set[str]) -> None:
        """把某一期已成功的渠道写回状态字典。"""
        deliveries = state.get("notified_channels")
        if not isinstance(deliveries, dict):
            deliveries = {}
        deliveries[target_issue] = sorted(sent_ids)
        # 只保留最近 20 个目标期号，避免运行状态无限增长。
        state["notified_channels"] = dict(list(deliveries.items())[-20:])

    def _load_state(self) -> dict[str, Any]:
        """Read the committed PostgreSQL state; database failures propagate."""
        return read_state(self.state_path)

    def run(
        self,
        *,
        update: bool = True,
        notify: bool = True,
        force_notify: bool = False,
        expected_latest_date: str | None = None,
        manual_retry: bool = False,
        allow_generate: bool = True,
    ) -> dict[str, Any]:
        """先确认新开奖，再生成；任何重试都复用持久化调用账本。"""
        with operation_lock(self.runtime_dir):
            if self.restarting.is_set():
                raise OperationBusy("服务即将重启，已停止新任务")
            return self._run(update=update, notify=notify, force_notify=force_notify,
                             expected_latest_date=expected_latest_date, manual_retry=manual_retry, allow_generate=allow_generate)

    def _event(self, key: str, title: str, message: str, *, prediction=None) -> None:
        path = self.runtime_dir / "notification_events.json"
        events = read_state(path)
        if key not in events or (prediction is not None and
                                 events[key].get("prediction", {}).get("data_fingerprint") != prediction.get("data_fingerprint")):
            events[key] = {"title": title, "message": message, "attempts": {}, "sent": [],
                           **({"prediction": prediction} if prediction is not None else {})}
            # 每期只有少量事件，保留最近 120 个，包括失败记录；单次费用与通知重试均有上限。
            save_state(path, dict(list(events.items())[-120:]))

    def flush_events(self, *, only_key=None) -> list[str]:
        """只重试通知（每渠道最多三次），绝不生成预测。调用者持有操作锁。"""
        path = self.runtime_dir / "notification_events.json"
        events = read_state(path)
        sent_now = []
        for key, event in events.items():
            if only_key is not None and key != only_key:
                continue
            if event.get("obsolete"):
                continue
            if "prediction" in event:
                draws = self.load_func(self.data_path)
                saved = event["prediction"]
                if saved.get("based_on_issue") != draws[0]["issue"] or saved.get("data_fingerprint") != draws_fingerprint(draws):
                    event["obsolete"] = True
                    save_state(path, events)
                    continue  # 不补发过期或历史更正之前的旧预测。
            for index, notifier in enumerate(self.notifiers):
                channel = self._notifier_id(notifier, index)
                count = event["attempts"].get(channel, 0)
                if channel in event["sent"] or count >= 3 or (key, channel) in self._delivery_attempted:
                    continue
                self._delivery_attempted.add((key, channel))
                event["attempts"][channel] = count + 1
                save_state(path, events)
                try:
                    if "prediction" in event:
                        notifier.send(event["prediction"])
                    else:
                        notifier.send_event(event["title"], event["message"])
                except Exception:
                    event.setdefault("errors", {})[channel] = "通知投递失败"
                    event["last_error"] = "通知投递失败，最多尝试三次；不会调用 AI"
                else:
                    event["sent"].append(channel)
                    event.setdefault("errors", {}).pop(channel, None)
                    if not event["errors"]:
                        event.pop("last_error", None)
                    sent_now.append(channel)
                    self._sent_now.append(channel)
                save_state(path, events)
        return sent_now

    def _retire_waiting_events(self, latest):
        """开奖追上后不再补发已失效的等待提醒。"""
        path = self.runtime_dir / "notification_events.json"
        events = read_state(path)
        changed = False
        for key, event in events.items():
            if key.startswith("waiting:") and key.removeprefix("waiting:") <= latest.get("date", ""):
                event["obsolete"] = True
                changed = True
        if changed:
            save_state(path, events)

    def _status(self, status: str, message: str, **extra) -> None:
        save_state(self.status_path, {"status": status, "message": message, **extra})

    def startup(self, boot_id: str) -> None:
        """每次进程启动发一次有效缓存；没有缓存仅发状态，不触发 AI。"""
        with operation_lock(self.runtime_dir):
            self._delivery_attempted = set()
            self._sent_now = []
            draws = self.load_func(self.data_path)
            prediction = cached_prediction(self.runtime_dir, draws, self.profile)
            if prediction is not None:
                PredictionJournal(self.runtime_dir).record(prediction, origin="cache_import", known_draws=draws)
            PredictionJournal(self.runtime_dir).reconcile(draws)
            if prediction is None:
                save_state(self.runtime_dir / "generation_gate.json", {"manual_issue": draws[0]["issue"]})
            key = f"boot:{boot_id}"
            events_path = self.runtime_dir / "notification_events.json"
            events = read_state(events_path)
            for old_key, event in events.items():
                if old_key.startswith("boot:") and old_key != key:
                    event["obsolete"] = True
            save_state(events_path, events)
            self._event(key, "大乐透服务已重启",
                        "服务已启动，暂无与当前数据匹配的预测。请通过 SSH 管理页确认生成；重启未调用 AI。",
                        prediction=prediction)
            if prediction is not None:
                # 该缓存的常规推送由本次启动事件承接，避免到点后同一缓存又发一遍。
                normal_key = "prediction:" + prediction["target_issue"]
                self._event(normal_key, "大乐透候选", "", prediction=prediction)
                events = read_state(events_path)
                events[normal_key]["obsolete"] = True
                save_state(events_path, events)
            self.flush_events(only_key=key)

    def retry_notifications(self):
        with operation_lock(self.runtime_dir):
            if self.restarting.is_set():
                return []
            self._delivery_attempted = set()
            self._sent_now = []
            return self.flush_events()

    def manual_draw(self, draw, *, confirm_replace=False):
        with operation_lock(self.runtime_dir):
            self._delivery_attempted = set()
            self._sent_now = []
            if self.restarting.is_set():
                raise OperationBusy("服务即将重启，已停止录入")
            saved = add_manual_draw(self.data_path, draw, confirm_replace=confirm_replace)
            record_divination_time(self.runtime_dir, saved["issue"], source="manual")
            PredictionJournal(self.runtime_dir).reconcile(self.load_func(self.data_path))
            self._retire_waiting_events(self.load_func(self.data_path)[0])
            self._status("manual_saved", "人工开奖已保存并排队通知；未调用 AI，请单独确认生成", latest_issue=saved["issue"])
            self._draw_event(saved, manual=True)
            self.flush_events()
            return saved

    def _draw_event(self, draw, *, manual=False):
        digest = draws_fingerprint([draw])[:12]
        self._event(f"draw:{draw['issue']}:{digest}", "大乐透实际开奖",
                    f"{draw['issue']} 期（{draw.get('date')}）\n前区：{' '.join(draw.get('front', []))}\n后区：{' '.join(draw.get('back', []))}\n来源：{'人工核准' if manual else '500 第三方历史页'}。这是实际开奖记录，不是候选预测。")

    def reconcile(self):
        """管理员免费核对，不更新远端、不生成、不发通知。"""
        with operation_lock(self.runtime_dir):
            if self.restarting.is_set():
                raise OperationBusy("服务即将重启，已停止新任务")
            return PredictionJournal(self.runtime_dir).reconcile(self.load_func(self.data_path))

    def _run(self, *, update, notify, force_notify, expected_latest_date, manual_retry, allow_generate):
        self._delivery_attempted = set()
        self._sent_now = []
        update_result = None
        if update:
            try:
                update_result = self.update_func(self.data_path)
                if (isinstance(update_result, dict)
                        and (update_result.get("added") or update_result.get("updated"))
                        and isinstance(update_result.get("latest_issue"), str)):
                    record_divination_time(
                        self.runtime_dir,
                        update_result["latest_issue"],
                        source="remote",
                    )
            except Exception:
                key = expected_latest_date or self.load_func(self.data_path)[0].get("date", "unknown")
                message = "开奖获取失败，已停止本轮 AI。请通过 SSH 管理页手动录入；后续仅检查数据，不会使用旧开奖调用 AI。"
                self._status("update_failed", message)
                if notify:
                    event_key = f"waiting:{key}"
                    self._event(event_key, "大乐透开奖未更新", message)
                    sent = self.flush_events(only_key=event_key)
                else:
                    sent = []
                return {"fresh": False, "prediction": None, "update": update_result, "notified": bool(sent), "notified_channels": sent}
        draws = self.load_func(self.data_path)
        PredictionJournal(self.runtime_dir).reconcile(draws)
        latest = draws[0]
        fresh = expected_latest_date is None or latest.get("date") == expected_latest_date
        if not fresh:
            message = f"开奖源尚未更新到 {expected_latest_date}，本地截至 {latest.get('issue')} 期。未调用 AI。可通过 SSH 管理页手动录入。"
            self._status("waiting_draw", message, latest_issue=latest["issue"])
            if notify:
                event_key = f"waiting:{expected_latest_date}"
                self._event(event_key, "大乐透开奖未更新", message)
                sent = self.flush_events(only_key=event_key)
            else:
                sent = []
            return {"fresh": False, "prediction": None, "update": update_result, "notified": bool(sent), "notified_channels": sent}
        self._retire_waiting_events(latest)
        if notify:
            manual = read_state(self.data_path.with_name("manual_draws.json"))
            self._draw_event(latest, manual=latest["issue"] in manual)
            self.flush_events()
        manual = read_state(self.data_path.with_name("manual_draws.json"))
        gate = read_state(self.runtime_dir / "generation_gate.json")
        if not allow_generate or ((latest["issue"] in manual or gate.get("manual_issue") == latest["issue"]) and not manual_retry
                                  and cached_prediction(self.runtime_dir, draws, self.profile) is None):
            self._status("awaiting_generation", "开奖已保存；等待管理员确认生成，未调用 AI", latest_issue=latest["issue"])
            sent = sorted(set(self._sent_now))
            return {"fresh": True, "prediction": None, "update": update_result, "notified": bool(sent), "notified_channels": sent}
        try:
            prediction = self.store.generate(draws, manual_retry=manual_retry, locked=True)
        except Exception as exc:
            message = "AI 生成未完成，本期自动尝试已停止。重启/刷新不会再次调用；请通过管理页检查状态并确认手动重试。"
            self._status("generation_blocked", message, latest_issue=latest["issue"], error_type=type(exc).__name__)
            if notify:
                self._event(f"ai-failed:{latest['issue']}", "大乐透预测暂停", message)
                self.flush_events()
            if not isinstance(exc, GenerationBlocked):
                # 不泄漏异常链；详细协议错误由独立安全诊断处理。
                raise GenerationBlocked(message) from None
            raise

        notified_channels = []
        if notify:
            events_path = self.runtime_dir / "notification_events.json"
            events = read_state(events_path)
            failed_event = events.get("ai-failed:" + latest["issue"])
            if failed_event is not None:
                failed_event["obsolete"] = True
                save_state(events_path, events)
            # 兼容旧发送状态；正常周期同目标期号只创建一个预测事件。
            target_issue = prediction["target_issue"]
            key = f"prediction:{target_issue}"
            if force_notify:
                from uuid import uuid4
                key += f":manual:{uuid4().hex}"
            self._event(key, "大乐透候选", "", prediction=prediction)
            events_path = self.runtime_dir / "notification_events.json"
            events = read_state(events_path)
            legacy = self._load_state()
            sent_ids = legacy.get("notified_channels", {}).get(target_issue, [])
            if not sent_ids and legacy.get("last_notified_issue") == target_issue and self.notifiers:
                sent_ids = [self._notifier_id(self.notifiers[0], 0)]
            if not force_notify:
                events[key]["sent"] = sorted(set(events[key]["sent"]) | set(sent_ids))
                save_state(events_path, events)
            notified_channels = self.flush_events()
        self._status("ready", "预测已保存；网页只读缓存，通知重试不调用 AI", latest_issue=latest["issue"], target_issue=prediction["target_issue"])

        notified_channels = sorted(set(self._sent_now))
        return {
            "prediction": prediction,
            "update": update_result,
            "notified": bool(notified_channels),
            "notification": None,
            "notified_channels": notified_channels,
            "fresh": fresh,
        }

