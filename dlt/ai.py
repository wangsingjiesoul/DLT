"""OpenAI-compatible AI 候选重排客户端。"""

from __future__ import annotations

import hashlib
import json
from http.client import HTTPException
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen


MAX_AI_RESPONSE_BYTES = 262_144


class AIConfigError(ValueError):
    """AI 配置缺失或存在不安全值。"""


class AISelectionError(RuntimeError):
    """AI 服务调用失败或返回内容不可用。"""


def _chat_completions_endpoint(base_url: str) -> str:
    """校验基础地址并补齐 OpenAI-compatible 的标准接口路径。"""
    value = base_url.strip().rstrip("/")
    if not value or len(value) > 2_048:
        raise AIConfigError("AI_BASE_URL 未配置或长度异常")
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise AIConfigError("AI_BASE_URL 必须是有效的 http 或 https 地址")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise AIConfigError("AI_BASE_URL 不能包含账号、密码、查询参数或锚点")
    path = parsed.path.rstrip("/")
    if not path.endswith("/chat/completions"):
        path = f"{path}/chat/completions"
    return urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))


def _content_json(content: str) -> dict[str, Any]:
    """解析模型文本；兼容某些模型习惯添加的 Markdown 代码围栏。"""
    value = content.strip()
    if value.startswith("```") and value.endswith("```"):
        lines = value.splitlines()
        if len(lines) >= 3:
            value = "\n".join(lines[1:-1]).strip()
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError, RecursionError) as exc:
        raise AISelectionError("AI 模型未返回有效 JSON") from exc
    if not isinstance(parsed, dict):
        raise AISelectionError("AI 模型返回的 JSON 顶层必须是对象")
    return parsed


def _response_object(value: str) -> dict[str, Any]:
    """仅接受上游协议对象；异常只使用固定文案，不带响应体或服务商 URL。"""
    try:
        result = json.loads(value)
    except (ValueError, RecursionError) as exc:
        raise AISelectionError("AI 服务返回了无法识别的响应") from exc
    if not isinstance(result, dict):
        raise AISelectionError("AI 服务响应结构无效")
    if result.get("error") is not None:
        raise AISelectionError("AI 服务返回了错误响应")
    return result


def _sse_content(value: str) -> str:
    """按 SSE 空行分隔事件，拼接首个候选的回答，绝不混入 reasoning 内容。"""
    parts: list[str] = []
    data_lines: list[str] = []
    event_type = ""
    finished = False
    done = False
    # 只处理完整事件；最后一个事件没有空行分隔时，不把其结束标记当作已收到。
    lines = value.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for line in lines[:-1]:
        if line:
            if line.startswith(":"):
                continue  # 注释/心跳不属于回答。
            field, _, field_value = line.partition(":")
            if field_value.startswith(" "):
                field_value = field_value[1:]
            if field == "data":
                data_lines.append(field_value)
            elif field == "event":
                event_type = field_value
            continue

        if event_type == "error":
            raise AISelectionError("AI 服务返回了流式错误")
        data = "\n".join(data_lines).strip()
        data_lines = []
        event_type = ""
        if not data:
            continue
        if data == "[DONE]":
            done = True
            break
        result = _response_object(data)
        choices = result.get("choices")
        if not isinstance(choices, list):
            raise AISelectionError("AI 流式响应缺少候选列表")
        for choice in choices:
            if not isinstance(choice, dict):
                raise AISelectionError("AI 流式候选结构无效")
            if choice.get("index", 0) != 0:
                continue
            delta = choice.get("delta", {})
            if not isinstance(delta, dict):
                raise AISelectionError("AI 流式文本结构无效")
            content = delta.get("content")
            if content is not None:
                if not isinstance(content, str):
                    raise AISelectionError("AI 模型响应内容不是文本 JSON")
                if content and finished:
                    raise AISelectionError("AI 流式响应在结束后仍返回文本")
                parts.append(content)
            reason = choice.get("finish_reason")
            if reason is not None:
                if reason != "stop":
                    raise AISelectionError("AI 回答未正常完成（截断、过滤或非文本输出）")
                finished = True
    if not (done or finished) or (not done and (data_lines or event_type or lines[-1])):
        raise AISelectionError("AI 流式响应未完整结束")
    content = "".join(parts)
    if not content.strip():
        raise AISelectionError("AI 流式响应没有可用回答文本")
    return content


def _response_content(body: bytes, content_type: str) -> str:
    """兼容普通 JSON 和强制返回 SSE 的网关，响应头错误时也能识别事件前缀。"""
    try:
        value = body.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AISelectionError("AI 服务响应不是有效 UTF-8") from exc
    stripped = value.lstrip()
    if "text/event-stream" in content_type.lower() or stripped.startswith(("data:", "event:", ":", "id:")):
        return _sse_content(value)
    result = _response_object(value)
    try:
        choice = result["choices"][0]
        content = choice["message"]["content"]
        reason = choice.get("finish_reason")
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise AISelectionError("AI 服务返回了无法识别的响应") from exc
    if reason is not None and reason != "stop":
        raise AISelectionError("AI 回答未正常完成（截断、过滤或非文本输出）")
    if not isinstance(content, str):
        raise AISelectionError("AI 模型响应内容不是文本 JSON")
    return content


class OpenAICompatibleSelector:
    """共享有界 HTTP 传输，分别支持候选重排和十组原始号码。"""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout: int = 30,
        opener: Callable[..., Any] = urlopen,
        max_response_bytes: int = MAX_AI_RESPONSE_BYTES,
    ) -> None:
        """校验运行时配置并保存连接参数；API Key 永远只保存在实例内存中。"""
        key = api_key.strip()
        model = model.strip()
        if not key or len(key) > 4_096 or "\r" in key or "\n" in key:
            raise AIConfigError("AI_API_KEY 未配置或格式异常")
        if not model or len(model) > 200 or "\r" in model or "\n" in model:
            raise AIConfigError("AI_MODEL 未配置或格式异常")
        if not 1 <= timeout <= 120:
            raise AIConfigError("AI_TIMEOUT 必须在 1 到 120 秒之间")
        if not 1_024 <= max_response_bytes <= 1_048_576:
            raise AIConfigError("AI 响应大小限制无效")

        self._endpoint = _chat_completions_endpoint(base_url)
        self._api_key = key
        self.model = model
        self.timeout = timeout
        self._opener = opener
        self.max_response_bytes = max_response_bytes
        fingerprint = hashlib.sha256(f"{self._endpoint}|{self.model}".encode("utf-8")).hexdigest()[:12]
        self.profile_id = f"openai-compatible:{fingerprint}"

    def select(self, selection_request: dict[str, Any]) -> dict[str, Any]:
        """发送候选摘要并返回模型选择；网络与响应异常会被转换为安全错误。"""
        constraints = selection_request.get("portfolio_constraints", {})
        ticket_count = constraints.get("ticket_count", 3)
        total_cost = constraints.get("total_cost_yuan", ticket_count * 3)
        system_prompt = (
            "你是大乐透候选组合重排器。你不能创造、修改或补充号码，只能从用户提供的候选 ID 中选择。"
            "候选中的频率、遗漏和结构字段已经由历史开奖计算，术数分是文化娱乐性信号。"
            f"必须按 selection_quotas 为 balanced、trend、explore 选择共{ticket_count}个候选；缺少配额字段时三种策略各选一个。"
            "优先参考既定90%统计、10%术数的混合分，兼顾组合覆盖差异。"
            "所有候选的前区五号码组合必须互不相同，即使后区不同也不能复用同一前区。"
            f"每注均追加，合计3元，本期{ticket_count}注共{total_cost}元；追加只影响成本和奖金资格，不影响中奖概率或选号约束。"
            "在这个硬约束下作次级排序；号码间部分重合不会改变一二等奖理论概率。"
            "不要把热号、冷号、遗漏、术数或 AI 判断描述为概率优势。"
            "只返回 JSON 对象，格式为："
            '{"selections":[{"strategy":"balanced","candidate_id":"...","reason":"不超过80字"}]}。'
            "selections 数组按指定总数和各策略配额完整填写，每项仅返回上述三个字段。"
            "开奖结果是独立随机事件，不得声称选择能提高中奖概率。"
        )
        return self._request_json(system_prompt, selection_request)

    def predict_seeds(self, seed_request: dict[str, Any]) -> dict[str, Any]:
        """单次请求十组参考号码；号码由调用方验证后才可参与采样。"""
        system_prompt = (
            "你是大乐透号码参考生成器。根据用户提供的已知历史，给出恰好10组参考号码，供本地系统转换为采样权重。"
            "每组front恰好5个01到35的不同号码，back恰好2个01到12的不同号码，均升序且用两位字符串。"
            "10组完整前区组合必须互不相同；单个号码允许在不同组中出现。"
            "只返回JSON对象：{\"seeds\":[{\"front\":[\"01\",\"02\",\"03\",\"04\",\"05\"],\"back\":[\"01\",\"02\"]}]}，seeds完整填写10项。"
            "不要返回候选ID、解释、工具调用或声称掌握未来开奖结果。历史与AI判断不能证明中奖概率优势。"
        )
        return self._request_json(system_prompt, seed_request)

    def _request_json(self, system_prompt: str, user_request: dict[str, Any]) -> dict[str, Any]:
        """一次有界请求；不自动重试，普通 JSON 与 SSE 使用同一解析器。"""
        payload = {
            "model": self.model,
            # 明确请求非流式；某些兼容网关仍返回 SSE，响应端也必须兼容。
            "stream": False,
            "messages": [
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": json.dumps(user_request, ensure_ascii=False, separators=(",", ":")),
                },
            ],
        }
        request = Request(
            self._endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json; charset=utf-8",
                "Accept": "application/json",
                "User-Agent": "DLTDataBot/0.4",
            },
            method="POST",
        )
        try:
            # 只读取有限大小的响应，防止异常服务返回超大内容占满内存。
            with self._opener(request, timeout=self.timeout) as response:
                response_body = response.read(self.max_response_bytes + 1)
                content_type = getattr(response, "headers", {}).get("Content-Type", "")
        except HTTPError as exc:
            raise AISelectionError(f"AI 服务返回 HTTP {exc.code}") from exc
        except (URLError, TimeoutError, OSError, HTTPException) as exc:
            raise AISelectionError("AI 服务网络请求失败") from exc
        if len(response_body) > self.max_response_bytes:
            raise AISelectionError("AI 服务响应超过大小限制")
        return _content_json(_response_content(response_body, content_type))
