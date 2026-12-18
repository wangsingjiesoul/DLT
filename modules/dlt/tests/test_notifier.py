"""通知测试：离线检查消息格式、请求载荷、返回值和凭证保护。"""

import json
import unittest
from io import BytesIO
from urllib.error import HTTPError
from modules.dlt.backend.coverage import portfolio_coverage, validate_three_ticket_portfolio

from modules.dlt.backend.notifier import (
    NotificationConfigError,
    PushPlusNotifier,
    QmsgNotifier,
    format_prediction_markdown,
    format_prediction_text,
)


PREDICTION = {
    "target_issue": "26122",
    "target_date": "2026-10-26",
    "based_on_issue": "26121",
    "recommendations": [
        {"strategy": "balanced", "label": "均衡", "front": ["03", "10", "21", "26", "33"], "back": ["01", "07"], "score": 82},
    ],
}


class FakeResponse:
    body = b'{"code":200,"msg":"success"}'

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _limit=-1):
        return self.body


class FakeQmsgResponse(FakeResponse):
    body = b'{"success":true,"message":"ok","code":0,"data":42}'


class NotifierTests(unittest.TestCase):
    def test_divination_time_methods_weights_and_split_scores_are_included(self):
        prediction = {
            **PREDICTION,
            "recommendations": [{
                **PREDICTION["recommendations"][0],
                "statistical_score": 81.25,
                "divination_score": 66.5,
                "hybrid_score": 79.78,
                "score": 80,
            }],
            "divination": {
                "acquired_at": "2026-10-24T22:41:00+08:00",
                "methods": {
                    "meihua": {"base": {"label": "上乾下坎"}, "moving_line": 3},
                    "xiaoliuren": {"palace": "速喜"},
                    "liuyao": {"base": {"label": "上离下震"}},
                    "bazi_wuxing": {"pillars": {"year": "丙午", "month": "戊戌", "day": "甲子", "time": "乙亥"}},
                    "hetu_luoshu": {"palace_numbers": [1, 3, 5, 8]},
                },
            },
        }
        for formatter in (format_prediction_text, format_prediction_markdown):
            message = formatter(prediction)
            self.assertIn("起卦时刻：2026-10-24T22:41:00+08:00", message)
            self.assertIn("统计 90% + 术数 10%", message)
            self.assertIn("梅花 上乾下坎（动3爻）", message)
            self.assertIn("小六壬 速喜", message)
            self.assertIn("混合 79.78", message)
            self.assertIn("统计 81.25 / 术数 66.5", message)

    def test_three_ticket_notice_has_exact_probability_and_fits_qmsg_limit(self):
        prediction = dict(PREDICTION)
        prediction["ai"] = {"enabled": True, "used": True, "model": "x" * 200}
        prediction["recommendations"] = [
            {**PREDICTION["recommendations"][0], "front": ["03", "10", "21", "26", f"{number:02d}"], "selection_reason": "长" * 160}
            for number in (33, 34, 35)
        ]
        prediction["portfolio"] = validate_three_ticket_portfolio(prediction["recommendations"])
        for formatter in (format_prediction_text, format_prediction_markdown):
            message = formatter(prediction)
            self.assertIn("3 注", message)
            self.assertIn("每注追加 · 合计 ¥9", message)
            self.assertIn("基本 ¥6 + 追加 ¥3", message)
            self.assertIn("追加不改变中奖概率", message)
            self.assertNotIn("不含追加", message)
            self.assertIn("3/1020272", message)
            self.assertIn("约 1/340,091", message)
            self.assertIn("不是模型预测优势", message)
        self.assertLessEqual(len(format_prediction_text(prediction)), 1800)

    def test_old_portfolio_is_not_mislabeled_as_additional(self):
        portfolio = portfolio_coverage(PREDICTION["recommendations"])
        for key in ("additional_enabled", "additional_cost_yuan", "cost_per_ticket_yuan", "total_cost_yuan"):
            portfolio.pop(key)
        prediction = {**PREDICTION, "portfolio": portfolio}
        for formatter in (format_prediction_text, format_prediction_markdown):
            message = formatter(prediction)
            self.assertIn("基本投注 ¥2（不含追加）", message)
            self.assertNotIn("每注追加", message)

    def test_markdown_contains_numbers_and_risk_notice(self):
        text = format_prediction_markdown(PREDICTION)
        self.assertIn("03 10 21 26 33", text)
        self.assertIn("01 07", text)
        self.assertIn("不等同于中奖概率", text)

    def test_plain_text_contains_numbers_without_markdown_headings(self):
        text = format_prediction_text(PREDICTION)
        self.assertIn("03 10 21 26 33", text)
        self.assertIn("26-122", text)
        self.assertNotIn("##", text)

    def test_ai_status_and_reason_are_included(self):
        prediction = dict(PREDICTION)
        prediction["ai"] = {"enabled": True, "used": True, "model": "example-model"}
        prediction["recommendations"] = [dict(PREDICTION["recommendations"][0], selection_reason="结构覆盖更均衡")]
        text = format_prediction_text(prediction)
        self.assertIn("AI 重排：已使用 example-model", text)
        self.assertIn("AI 理由：结构覆盖更均衡", text)

    def test_qmsg_send_builds_json_payload(self):
        captured = {}

        def opener(request, timeout):
            captured["url"] = request.full_url
            captured["payload"] = json.loads(request.data.decode("utf-8"))
            captured["timeout"] = timeout
            return FakeQmsgResponse()

        notifier = QmsgNotifier(key="test-key-123", opener=opener)
        response = notifier.send(PREDICTION)
        self.assertTrue(response["success"])
        self.assertTrue(captured["url"].endswith("/v3/jsend/test-key-123"))
        self.assertIn("03 10 21 26 33", captured["payload"]["msg"])
        self.assertNotIn("group", captured["payload"])

    def test_invalid_qmsg_group_is_rejected(self):
        with self.assertRaises(NotificationConfigError):
            QmsgNotifier(key="test-key-123", group="not-a-group")

    def test_qmsg_http_error_does_not_expose_key(self):
        def opener(request, timeout):
            raise HTTPError(
                request.full_url,
                400,
                "bad request",
                {},
                BytesIO(b'{"success":false,"message":"invalid key"}'),
            )

        notifier = QmsgNotifier(key="secret-key-123", opener=opener)
        with self.assertRaisesRegex(RuntimeError, "Qmsg HTTP 400") as context:
            notifier.send(PREDICTION)
        self.assertNotIn("secret-key-123", str(context.exception))

    def test_missing_token_is_rejected(self):
        with self.assertRaises(NotificationConfigError):
            PushPlusNotifier(token="")

    def test_send_builds_pushplus_json_payload(self):
        captured = {}

        def opener(request, timeout):
            captured["url"] = request.full_url
            captured["payload"] = json.loads(request.data.decode("utf-8"))
            captured["timeout"] = timeout
            return FakeResponse()

        notifier = PushPlusNotifier(
            token="test-token",
            channel="qq",
            option="qq-config-code",
            opener=opener,
        )
        response = notifier.send(PREDICTION)
        self.assertEqual(response["code"], 200)
        self.assertEqual(captured["payload"]["token"], "test-token")
        self.assertEqual(captured["payload"]["channel"], "qq")
        self.assertNotIn("to", captured["payload"])
        self.assertEqual(captured["payload"]["option"], "qq-config-code")
        self.assertNotIn("test-token", format_prediction_markdown(PREDICTION))

    def test_qq_group_option_rejects_friend_or_topic_target(self):
        with self.assertRaises(NotificationConfigError):
            PushPlusNotifier(
                token="test-token",
                channel="qq",
                recipient="friend-token",
                option="qq-group-code",
            )


if __name__ == "__main__":
    unittest.main()

