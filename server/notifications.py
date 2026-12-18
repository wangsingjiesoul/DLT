"""Shared notification transport for draw and gold services."""

from __future__ import annotations

import json
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

PUSHPLUS_ENDPOINT = "https://www.pushplus.plus/send"
MAX_RESPONSE_BYTES = 65_536


class NotificationConfigError(ValueError):
    """通知配置不完整或不安全。"""


class NotificationError(RuntimeError):
    """通知服务拒绝或未完成请求。"""


class PushPlusClient:
    """通过 PushPlus 向微信或已配置的 QQ 通道发送 Markdown。"""

    def __init__(
        self,
        token: str,
        *,
        channel: str = "wechat",
        topic: str | None = None,
        recipient: str | None = None,
        option: str | None = None,
        opener: Callable[..., Any] = urlopen,
        timeout: int = 15,
    ) -> None:
        """保存渠道配置并在发请求前校验明显错误。"""
        token = token.strip()
        channel = channel.strip().lower()
        if not token or len(token) > 256:
            raise NotificationConfigError("PUSHPLUS_TOKEN 未配置或长度异常")
        if channel not in {"wechat", "qq"}:
            raise NotificationConfigError("PUSHPLUS_CHANNEL 仅支持 wechat 或 qq")
        self._token = token
        self.channel = channel
        self.notification_id = f"pushplus:{channel}"
        self.topic = topic.strip() if topic else None
        self.recipient = recipient.strip() if recipient else None
        self.option = option.strip() if option else None
        if self.channel == "qq" and self.option and (self.topic or self.recipient):
            raise NotificationConfigError("QQ 群/指定机器人配置不能与 PUSHPLUS_TOPIC 或 PUSHPLUS_TO 同时使用")
        self._opener = opener
        self.timeout = timeout

    def send_event(self, title: str, message: str) -> dict[str, Any]:
        """复用现有渠道发送独立状态/开奖消息。"""
        payload: dict[str, Any] = {
            "token": self._token,
            "title": title,
            "content": message,
            "template": "markdown",
            "channel": self.channel,
        }
        if self.topic:
            payload["topic"] = self.topic
        if self.recipient:
            payload["to"] = self.recipient
        if self.option:
            payload["option"] = self.option
        request = Request(
            PUSHPLUS_ENDPOINT,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": "DLTDataBot/0.2"},
            method="POST",
        )
        try:
            with self._opener(request, timeout=self.timeout) as response:
                response_body = response.read(MAX_RESPONSE_BYTES + 1)
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            raise NotificationError(f"PushPlus 请求失败: {exc}") from exc
        if len(response_body) > MAX_RESPONSE_BYTES:
            raise NotificationError("PushPlus 响应超过大小限制")
        try:
            result = json.loads(response_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise NotificationError("PushPlus 返回了无效 JSON") from exc
        if result.get("code") != 200:
            raise NotificationError(f"PushPlus 未接受消息: {result.get('msg', 'unknown error')}")
        return result
