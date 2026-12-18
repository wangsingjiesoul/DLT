"""将大乐透候选号码发送到可配置的消息通知渠道。"""

from __future__ import annotations

import json
import re
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


# 外部服务地址是固定常量，不能由公网请求动态指定，避免 SSRF。
PUSHPLUS_ENDPOINT = "https://www.pushplus.plus/send"
QMSG_ENDPOINT = "https://qmsg.zendee.cn/v3/jsend/{key}"
MAX_RESPONSE_BYTES = 65_536
QMSG_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{8,128}$")


class NotificationConfigError(ValueError):
    """通知配置不完整或不安全。"""


class NotificationError(RuntimeError):
    """通知服务拒绝或未完成请求。"""


def _ai_summary(prediction: dict[str, Any]) -> str:
    """生成不会包含 API Key 或接口地址的简短 AI 状态。"""
    ai = prediction.get("ai")
    if not isinstance(ai, dict) or not ai.get("enabled"):
        if isinstance(ai, dict) and ai.get("message"):
            return str(ai["message"])
        return "统计模式：未启用外部 AI"
    if ai.get("used"):
        model = re.sub(r"[^\w./:+-]", "", str(ai.get("model") or "已配置模型"))[:200] or "已配置模型"
        if ai.get("stage") == "seed_prior":
            return f"AI先验：{model} 提供10组参考；系统按75%统计+25%AI权重重新生成10注"
        return f"AI 重排：已使用 {model}"
    return "AI 重排：调用未完成，本次已回退统计排序"


def _escape_markdown(value: Any) -> str:
    """转义模型文本中的 Markdown 控制符，避免理由改变通知版式。"""
    return re.sub(r"([\\`*_{}\[\]()#+.!|>])", r"\\\1", str(value))


def _portfolio_summary(prediction: dict[str, Any]) -> list[str]:
    """展示精确组合概率，兼容尚未带覆盖字段的旧记录。"""
    portfolio = prediction.get("portfolio")
    if not isinstance(portfolio, dict):
        return []
    if portfolio.get("additional_enabled"):
        lines = [
            f"本期方案：{portfolio['ticket_count']} 注 · 每注追加 · 合计 ¥{portfolio['total_cost_yuan']}",
            f"成本明细：基本 ¥{portfolio['basic_cost_yuan']} + 追加 ¥{portfolio['additional_cost_yuan']}",
            "追加不改变中奖概率，奖金按当期开奖规则结算。",
        ]
    else:
        # 旧记录没有追加字段，不应被误标为已追加。
        lines = [f"本期方案：{portfolio['ticket_count']} 注 · 基本投注 ¥{portfolio['basic_cost_yuan']}（不含追加）"]
    lines.append(f"不同前区组合：{portfolio['unique_front_combinations']} 组")
    for label, key in (("一等奖", "first_prize"), ("二等奖", "second_prize"), ("一等奖或二等奖", "first_or_second_prize")):
        value = portfolio[key]
        approximate = f"（约 1/{value['one_in']:,.0f}）" if value["one_in"] else ""
        lines.append(f"至少一注中{label}：{value['fraction']}{approximate}")
    lines.append("以上为公平独立开奖下的理论覆盖，不是模型预测优势。")
    return lines


def _divination_summary(prediction: dict[str, Any]) -> list[str]:
    """通知只放紧凑审计摘要，完整排盘保留在网页和预测 JSON。"""
    divination = prediction.get("divination")
    if not isinstance(divination, dict):
        return []
    acquired_at = divination.get("acquired_at")
    methods = divination.get("methods")
    if not isinstance(acquired_at, str) or not isinstance(methods, dict):
        return []
    parts: list[str] = []
    meihua = methods.get("meihua", {})
    if isinstance(meihua, dict):
        label = (meihua.get("base") or {}).get("label") if isinstance(meihua.get("base"), dict) else None
        moving = meihua.get("moving_line")
        if label:
            parts.append(f"梅花 {label}" + (f"（动{moving}爻）" if moving else ""))
    xiaoliuren = methods.get("xiaoliuren", {})
    if isinstance(xiaoliuren, dict) and xiaoliuren.get("palace"):
        parts.append(f"小六壬 {xiaoliuren['palace']}")
    liuyao = methods.get("liuyao", {})
    if isinstance(liuyao, dict):
        label = (liuyao.get("base") or {}).get("label") if isinstance(liuyao.get("base"), dict) else None
        if label:
            parts.append(f"数字六爻 {label}")
    bazi = methods.get("bazi_wuxing", {})
    if isinstance(bazi, dict) and isinstance(bazi.get("pillars"), dict):
        parts.append("四柱 " + " ".join(str(value) for value in bazi["pillars"].values()))
    hetu = methods.get("hetu_luoshu", {})
    if isinstance(hetu, dict) and isinstance(hetu.get("palace_numbers"), list):
        parts.append("河洛九宫 " + "/".join(str(value) for value in hetu["palace_numbers"]))
    rows = [f"起卦时刻：{acquired_at}", "混合权重：统计 90% + 术数 10%"]
    if parts:
        rows.append("术数摘要：" + " · ".join(parts))
    return rows


def _ticket_score_text(item: dict[str, Any]) -> str:
    if all(key in item for key in ("statistical_score", "divination_score", "hybrid_score")):
        return (f"混合 {item['hybrid_score']}"
                f"（统计 {item['statistical_score']} / 术数 {item['divination_score']}）")
    label = item.get("score_label", "排序分")
    detail = f"（{item['score_detail']}）" if item.get("score_detail") else ""
    return f"{label} {item.get('score', '-')}{detail}"


def format_prediction_markdown(prediction: dict[str, Any]) -> str:
    """生成适合 PushPlus 的 Markdown 消息。"""
    lines = [
        f"## 大乐透 {prediction['target_issue']} 期候选",
        "",
        f"预计开奖日期：**{prediction.get('target_date', '待定')}**",
        f"数据截至：{prediction.get('based_on_issue', '-')} 期",
        _ai_summary(prediction),
        *_divination_summary(prediction),
        *_portfolio_summary(prediction),
        "",
    ]
    for index, item in enumerate(prediction.get("recommendations", []), start=1):
        front = " ".join(item["front"])
        back = " ".join(item["back"])
        lines.extend(
            [
                f"### {index}. {item.get('label', item.get('strategy', '候选'))}策略 · {_ticket_score_text(item)}",
                f"- 前区：**{front}**",
                f"- 后区：**{back}**",
                *([f"- AI 理由：{_escape_markdown(item['selection_reason'])}"] if item.get("selection_reason") else []),
                "",
            ]
        )
    lines.extend(
        [
            "> 开奖结果具有独立随机性；统计、术数和 AI 评分只用于候选排序，不等同于中奖概率。",
            "> 请设置预算上限，理性购彩。",
        ]
    )
    return "\n".join(lines)


def format_prediction_text(prediction: dict[str, Any]) -> str:
    """生成适合 QQ 单聊的纯文本消息，避免 Markdown 标记影响可读性。"""
    target_issue = str(prediction["target_issue"])
    based_on_issue = str(prediction.get("based_on_issue", "-"))
    if len(target_issue) == 5 and target_issue.isdigit():
        target_issue = f"{target_issue[:2]}-{target_issue[2:]}"
    if len(based_on_issue) == 5 and based_on_issue.isdigit():
        based_on_issue = f"{based_on_issue[:2]}-{based_on_issue[2:]}"
    lines = [
        f"大乐透 {target_issue} 期候选",
        f"预计开奖日期：{prediction.get('target_date', '待定')}",
        f"数据截至：{based_on_issue} 期",
        _ai_summary(prediction),
        *_divination_summary(prediction),
        *_portfolio_summary(prediction),
        "",
    ]
    compact = len(prediction.get("recommendations", [])) > 3
    for index, item in enumerate(prediction.get("recommendations", []), start=1):
        if compact:
            label = item.get('label', item.get('strategy', '候选'))
            score_label = '混合分' if 'hybrid_score' in item else item.get('score_label', '排序分')
            score = item.get('hybrid_score', item.get('score', '-'))
            lines.extend([f"{index:02d}. {label} · {score_label} {score}",
                          f"前区 {' '.join(item['front'])}  +  后区 {' '.join(item['back'])}"])
            continue
        lines.extend(
            [
                f"{index}. {item.get('label', item.get('strategy', '候选'))}策略（{_ticket_score_text(item)}）",
                f"前区：{' '.join(item['front'])}",
                f"后区：{' '.join(item['back'])}",
                *([f"AI 理由：{item['selection_reason']}"] if item.get("selection_reason") else []),
                "",
            ]
        )
    if compact:
        lines.extend(["", "完整评分、模型说明及 AI 理由见网页。"])
    lines.extend(
        [
            "开奖结果具有独立随机性；统计、术数和 AI 评分只用于候选排序，不等同于中奖概率。",
            "请设置预算上限，理性购彩。",
        ]
    )
    return "\n".join(lines)


class QmsgNotifier:
    """通过 Qmsg酱把纯文本候选发送到绑定的 QQ 单聊或群。"""

    def __init__(
        self,
        key: str,
        *,
        group: str | None = None,
        opener: Callable[..., Any] = urlopen,
        timeout: int = 15,
    ) -> None:
        """校验 Key 和可选群号；真实 Key 不保存在公开属性中。"""
        key = key.strip()
        if not QMSG_KEY_RE.fullmatch(key):
            raise NotificationConfigError("QMSG_KEY 未配置或格式异常")
        group = group.strip() if group else None
        if group is not None and (not group.isdigit() or len(group) > 20):
            raise NotificationConfigError("QMSG_GROUP 必须是 QQ 群号")
        self._endpoint = QMSG_ENDPOINT.format(key=key)
        self.group = group
        self.notification_id = f"qmsg:{group or 'direct'}"
        self._opener = opener
        self.timeout = timeout

    def send(self, prediction: dict[str, Any]) -> dict[str, Any]:
        """发送 QQ 纯文本；success=true 才视为本渠道成功。"""
        return self.send_event("大乐透候选", format_prediction_text(prediction))

    def send_event(self, title: str, message: str) -> dict[str, Any]:
        """开奖和失败提醒独立发送，不需要构造预测、更不会调用 AI。"""
        if len(message) > 1800:
            raise NotificationError("Qmsg 消息超过 1800 字符限制")
        payload: dict[str, Any] = {"msg": message}
        if self.group:
            payload["group"] = self.group
        request = Request(
            self._endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": "DLTDataBot/0.3"},
            method="POST",
        )
        try:
            with self._opener(request, timeout=self.timeout) as response:
                response_body = response.read(MAX_RESPONSE_BYTES + 1)
        except HTTPError as exc:
            # API Key 位于 URL 路径中，只读取安全的状态码和响应消息，不能输出完整 URL。
            try:
                error_body = exc.read(MAX_RESPONSE_BYTES).decode("utf-8", errors="replace")
                error_value = json.loads(error_body)
                detail = error_value.get("message") or error_value.get("reason") or "request rejected"
            except (AttributeError, json.JSONDecodeError):
                detail = "request rejected"
            raise NotificationError(f"Qmsg HTTP {exc.code}: {detail}") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise NotificationError("Qmsg 网络请求失败") from exc
        if len(response_body) > MAX_RESPONSE_BYTES:
            raise NotificationError("Qmsg 响应超过大小限制")
        try:
            result = json.loads(response_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise NotificationError("Qmsg 返回了无效 JSON") from exc
        if result.get("success") is not True:
            raise NotificationError(f"Qmsg 未接受消息: {result.get('message', 'unknown error')}")
        return result


class PushPlusNotifier:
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

    def send(self, prediction: dict[str, Any]) -> dict[str, Any]:
        """调用 PushPlus 接口；只有 code=200 才视为渠道成功。"""
        return self.send_event(f"大乐透 {prediction['target_issue']} 期候选号码", format_prediction_markdown(prediction))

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

