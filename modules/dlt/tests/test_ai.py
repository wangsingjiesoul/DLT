"""AI HTTP 客户端测试：不访问真实网络，也不消耗模型额度。"""

import json
import unittest
from io import BytesIO
from urllib.error import HTTPError
from http.client import IncompleteRead
from pathlib import Path

from modules.dlt.backend.ai import AIConfigError, AISelectionError, OpenAICompatibleSelector
from modules.dlt.backend.predictor import generate_prediction


class FakeResponse:
    """模拟 urllib 返回值，让测试可以完全离线运行。"""

    def __init__(self, body: bytes, content_type: str = "application/json"):
        self.body = body
        self.headers = {"Content-Type": content_type}

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _limit=-1):
        return self.body


def api_response(content: str) -> bytes:
    return json.dumps({"choices": [{"message": {"content": content}}]}).encode("utf-8")


def sse_event(content=None, *, finish_reason=None, index=0, **delta) -> str:
    if content is not None:
        delta["content"] = content
    return "data: " + json.dumps({
        "choices": [{"index": index, "delta": delta, "finish_reason": finish_reason}],
    }, ensure_ascii=False) + "\n\n"


class AIClientTests(unittest.TestCase):
    def select_body(self, body, content_type="text/event-stream", **kwargs):
        selector = OpenAICompatibleSelector(
            base_url="https://example.com/v1", api_key="unit-test-secret", model="example-model",
            opener=lambda *_args, **_kwargs: FakeResponse(body, content_type), **kwargs,
        )
        return selector.select({})

    def test_select_calls_chat_completions_and_parses_json(self):
        captured = {}
        model_result = {"selections": [{"strategy": "balanced", "candidate_id": "b-1", "reason": "结构均衡"}]}

        def opener(request, timeout):
            captured["url"] = request.full_url
            captured["authorization"] = request.headers["Authorization"]
            captured["payload"] = json.loads(request.data.decode("utf-8"))
            captured["timeout"] = timeout
            return FakeResponse(api_response(json.dumps(model_result, ensure_ascii=False)))

        selector = OpenAICompatibleSelector(
            base_url="https://example.com/v1",
            api_key="unit-test-secret",
            model="example-model",
            timeout=12,
            opener=opener,
        )
        result = selector.select({"candidates": []})

        self.assertEqual(result, model_result)
        self.assertEqual(captured["url"], "https://example.com/v1/chat/completions")
        self.assertEqual(captured["authorization"], "Bearer unit-test-secret")
        self.assertEqual(captured["payload"]["model"], "example-model")
        self.assertIs(captured["payload"]["stream"], False)
        self.assertEqual(captured["timeout"], 12)

    def test_forced_sse_joins_text_and_ignores_reasoning_role_and_usage(self):
        stream = ": keepalive\n\n" + sse_event(role="assistant")
        stream += sse_event(reasoning_content="do not parse this as answer")
        stream += sse_event('{"selections":') + sse_event("[]}", finish_reason="stop")
        stream += 'data: {"choices":[],"usage":{"total_tokens":1}}\n\n'
        stream += "data: [DONE]\n\n"
        self.assertEqual(self.select_body(stream.encode()), {"selections": []})

    def test_sse_content_sniffing_without_correct_header(self):
        stream = sse_event('{"selections":[]}') + "data: [DONE]\n\n"
        self.assertEqual(self.select_body(stream.encode(), "application/json"), {"selections": []})

    def test_sse_accepts_bom_crlf_multiline_data_and_normal_finish_without_done(self):
        chunk = json.dumps({"choices": [{"index": 0, "delta": {"content": '{"selections":[]}'}, "finish_reason": "stop"}]})
        stream = '\ufeff: ping\n\nevent: message\nid: 1\n' + "data: " + chunk.replace(', "delta"', ',\ndata: "delta"') + "\n\n"
        self.assertEqual(self.select_body(stream.replace("\n", "\r\n").encode()), {"selections": []})

    def test_sse_only_uses_first_choice(self):
        stream = sse_event("invalid", index=1) + sse_event('{"selections":[]}', finish_reason="stop")
        self.assertEqual(self.select_body(stream.encode()), {"selections": []})

    def test_sse_rejects_truncated_stream_even_if_content_is_valid_json(self):
        with self.assertRaisesRegex(AISelectionError, "未完整结束"):
            self.select_body(sse_event('{"selections":[]}').encode())
        with self.assertRaisesRegex(AISelectionError, "未完整结束"):
            self.select_body((sse_event('{"selections":[]}') + "data: [DONE]\n").encode())

    def test_incomplete_http_read_is_converted_to_safe_error(self):
        def opener(*_args, **_kwargs):
            raise IncompleteRead(b"unit-test-secret")

        selector = OpenAICompatibleSelector(base_url="https://example.com/v1", api_key="unit-test-secret", model="example-model", opener=opener)
        with self.assertRaisesRegex(AISelectionError, "网络请求失败") as error:
            selector.select({})
        self.assertNotIn("unit-test-secret", str(error.exception))

    def test_sse_rejects_abnormal_finish_reasons(self):
        for reason in ("length", "content_filter", "tool_calls", "unknown"):
            with self.subTest(reason=reason), self.assertRaises(AISelectionError):
                self.select_body((sse_event('{"selections":[]}', finish_reason=reason) + "data: [DONE]\n\n").encode())

    def test_sse_rejects_errors_and_invalid_event_shapes_without_leaking_body(self):
        for event in (
            'event: error\ndata: {"message":"unit-test-secret"}\n\n',
            'data: {"error":"unit-test-secret"}\n\n',
            'data: unit-test-secret\n\n', 'data: []\n\n',
            'data: {"choices":"unit-test-secret"}\n\n',
            'data: {"choices":[null]}\n\n',
            'data: {"choices":[{"delta":{"content":["unit-test-secret"]}}]}\n\n',
        ):
            with self.subTest(event=event), self.assertRaises(AISelectionError) as error:
                self.select_body((event + "data: [DONE]\n\n").encode())
            self.assertNotIn("unit-test-secret", str(error.exception))

    def test_empty_html_non_utf8_and_reasoning_only_are_rejected(self):
        for body, kind in ((b"", "application/json"), (b"<html>unit-test-secret</html>", "text/html"),
                           (b"\xff", "text/event-stream"),
                           ((sse_event(reasoning_content="unit-test-secret") + "data: [DONE]\n\n").encode(), "text/event-stream")):
            with self.subTest(body=body), self.assertRaises(AISelectionError) as error:
                self.select_body(body, kind)
            self.assertNotIn("unit-test-secret", str(error.exception))

    def test_response_size_limit_applies_to_json_and_sse(self):
        for kind in ("application/json", "text/event-stream"):
            with self.subTest(kind=kind), self.assertRaisesRegex(AISelectionError, "大小限制"):
                self.select_body(b"x" * 1025, kind, max_response_bytes=1024)

    def test_nonstream_abnormal_finish_is_rejected(self):
        body = json.dumps({"choices": [{"message": {"content": '{"selections":[]}'}, "finish_reason": "length"}]}).encode()
        with self.assertRaises(AISelectionError):
            self.select_body(body, "application/json")

    def test_markdown_fenced_json_is_accepted(self):
        selector = OpenAICompatibleSelector(
            base_url="https://example.com/v1",
            api_key="unit-test-secret",
            model="example-model",
            opener=lambda *_args, **_kwargs: FakeResponse(api_response('```json\n{"selections": []}\n```')),
        )
        self.assertEqual(selector.select({})["selections"], [])

    def test_invalid_model_json_is_rejected(self):
        selector = OpenAICompatibleSelector(
            base_url="https://example.com/v1",
            api_key="unit-test-secret",
            model="example-model",
            opener=lambda *_args, **_kwargs: FakeResponse(api_response("not-json")),
        )
        with self.assertRaisesRegex(AISelectionError, "有效 JSON"):
            selector.select({})

    def test_http_error_does_not_expose_api_key_or_response_body(self):
        def opener(request, timeout):
            raise HTTPError(
                request.full_url,
                401,
                "unauthorized",
                {},
                BytesIO(b'{"error":"unit-test-secret"}'),
            )

        selector = OpenAICompatibleSelector(
            base_url="https://example.com/v1",
            api_key="unit-test-secret",
            model="example-model",
            opener=opener,
        )
        with self.assertRaisesRegex(AISelectionError, "HTTP 401") as context:
            selector.select({})
        self.assertNotIn("unit-test-secret", str(context.exception))

    def test_timeout_is_reported_without_exposing_api_key(self):
        def opener(_request, timeout):
            raise TimeoutError("unit-test-secret")

        selector = OpenAICompatibleSelector(
            base_url="https://example.com/v1",
            api_key="unit-test-secret",
            model="example-model",
            opener=opener,
        )
        with self.assertRaisesRegex(AISelectionError, "网络请求失败") as context:
            selector.select({})
        self.assertNotIn("unit-test-secret", str(context.exception))

    def test_invalid_base_url_is_rejected(self):
        with self.assertRaises(AIConfigError):
            OpenAICompatibleSelector(
                base_url="file:///tmp/model",
                api_key="unit-test-secret",
                model="example-model",
            )


if __name__ == "__main__":
    unittest.main()
