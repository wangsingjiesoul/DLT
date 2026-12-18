"""预测原始快照与逐注复盘。只追加、不覆写；不联网、不调用 AI、不改代码。"""

from __future__ import annotations

import hashlib
import json
import random
import psycopg
from .database import connection
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .coverage import TICKET_COUNT, validate_ticket_count, validate_ticket_portfolio
from .data import ISSUE_RE, draws_fingerprint, validate_combination, validate_draws


SHANGHAI = timezone(timedelta(hours=8))
REVIEW_VERSION = "journal-review-v2-budget-groups"
NOTICE = "预测不等于实际购买；当前十注全追加模拟投入30元，历史三注按原9元记录。按相同注数核对与复盘；其他奖级和实际奖金待核准。历史统计不证明未来中奖率提高。"


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(body):
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _decode(row):
    if _digest(row["body"]) != row["checksum"]:
        raise RuntimeError("预测账本校验失败，请恢复备份；不会自动覆盖记录")
    return json.loads(row["body"])


def _hits(ticket, actual):
    front = sorted(set(ticket["front"]) & set(actual["front"]))
    back = sorted(set(ticket["back"]) & set(actual["back"]))
    return {"front_hits": len(front), "back_hits": len(back),
            "matched_front": front, "matched_back": back,
            "first_prize": len(front) == 5 and len(back) == 2,
            "second_prize": len(front) == 5 and len(back) == 1}


def _score(tickets):
    # 仅作为描述性命中指标，不是奖金，也不是高奖级概率。
    return max(t["front_hits"] * 3 + t["back_hits"] * 2 for t in tickets)


def _baseline(issue, actual, ticket_count=3):
    """固定种子的100组等预算随机组合；仅用于描述，不执行显著性挑选。"""
    validate_ticket_count(ticket_count)
    rng = random.Random("journal-baseline-v1:" + issue)
    scores = []
    for _ in range(100):
        fronts = set()
        tickets = []
        while len(tickets) < ticket_count:
            front = tuple(sorted(rng.sample(range(1, 36), 5)))
            if front in fronts:
                continue
            fronts.add(front)
            ticket = {"front": [f"{v:02d}" for v in front],
                      "back": [f"{v:02d}" for v in sorted(rng.sample(range(1, 13), 2))]}
            tickets.append(_hits(ticket, actual))
        scores.append(_score(tickets))
    return round(sum(scores) / len(scores), 4)


class PredictionJournal:
    def __init__(self, runtime_dir: Path, *, clock=None):
        self.storage = "postgresql"
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    @contextmanager
    def _connection(self, *, write=False):
        try:
            with connection() as db:
                if write:
                    # Dedicated transaction lock serializes version allocation across writers.
                    db.execute("SELECT pg_advisory_xact_lock(hashtext(current_schema()), 71421)")
                else:
                    db.execute("SET TRANSACTION READ ONLY")
                yield db
        except (psycopg.Error, json.JSONDecodeError) as exc:
            raise RuntimeError("PostgreSQL 预测账本无法读取或写入，未清空历史") from exc

    def record(self, prediction, *, origin="generation", known_draws=()):
        """发布前留档。导入/旧缓存永久标识补录，不能升级为事前记录。"""
        if origin not in {"generation", "chat_import", "cache_import"}:
            raise ValueError("未知预测来源")
        tickets = prediction.get("recommendations")
        ticket_count = len(tickets) if isinstance(tickets, list) else 0
        portfolio = validate_ticket_portfolio(tickets, expected_count=ticket_count)
        target = prediction.get("target_issue", "")
        basis = prediction.get("based_on_issue", "")
        if not isinstance(target, str) or not ISSUE_RE.fullmatch(target):
            raise ValueError("预测目标期号无效")
        if not isinstance(basis, str) or not ISSUE_RE.fullmatch(basis) or basis >= target:
            raise ValueError("预测必须基于目标期之前的数据")
        target_date = date.fromisoformat(prediction["target_date"])
        basis_date = date.fromisoformat(prediction["based_on_date"])
        if basis_date >= target_date:
            raise ValueError("预测日期必须晚于训练数据")
        if known_draws:
            latest = known_draws[0]
            if (basis != latest["issue"] or basis_date.isoformat() != latest["date"]
                    or prediction.get("data_fingerprint") != draws_fingerprint(known_draws)):
                raise ValueError("预测与实际训练数据不一致，拒绝发布")
        # 仅允许显式字段入账，不保存供应商原文、密钥、URL或模型自由文本。
        payload = {"target_issue": target, "target_date": target_date.isoformat(),
                   "based_on_issue": basis, "based_on_date": basis_date.isoformat(),
                   "model_version": str(prediction.get("model_version", "unknown"))[:120],
                   "generation_profile": str(prediction.get("generation_profile", "unknown"))[:160],
                   "data_fingerprint": str(prediction.get("data_fingerprint", ""))[:128],
                   "ai_used": prediction.get("ai", {}).get("used") is True,
                   "tickets": [{**validate_combination(t), "additional": True,
                                "strategy": t.get("strategy") if t.get("strategy") in {"balanced", "trend", "explore"}
                                else ("balanced", "trend", "explore")[index % 3]}
                               for index, t in enumerate(tickets)],
                   "simulated_cost_yuan": portfolio["total_cost_yuan"]}
        if "ai_seed" in prediction:
            from .ai_seeded import build_seed_reference
            if ticket_count != 10 or not isinstance(prediction["ai_seed"], dict):
                raise ValueError("AI先验留档必须是十注且包含合法来源号码")
            payload["ai_seed"] = build_seed_reference(prediction["ai_seed"].get("seeds"))
        identity = _digest(_json(payload))
        now = self.clock()
        if now.tzinfo is None:
            raise ValueError("账本时间必须包含时区")
        prospective = (origin == "generation" and target_date > now.astimezone(SHANGHAI).date()
                       and not any(draw["issue"] >= target for draw in known_draws))
        with self._connection(write=True) as db:
            previous = db.execute("SELECT * FROM dlt_predictions WHERE id=%s", (identity,)).fetchone()
            if previous:
                _decode(previous)
                return identity
            version = db.execute("SELECT count(*) AS n FROM dlt_predictions WHERE target_issue=%s", (target,)).fetchone()["n"] + 1
            item = {**payload, "id": identity, "version": version, "origin": origin,
                    "recorded_at": now.isoformat(), "prospective": prospective,
                    "eligibility_note": "目标日前自动留档" if prospective else
                    "补录/旧缓存/目标当日或已开奖，不纳入事前成绩"}
            body = _json(item)
            db.execute("""INSERT INTO dlt_predictions(id,target_issue,target_date,based_on_issue,based_on_date,
                version,origin,prospective,recorded_at,ticket_count,simulated_cost_yuan,model_version,
                generation_profile,data_fingerprint,body,checksum)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (identity,target,item["target_date"],basis,item["based_on_date"],version,origin,prospective,
                 item["recorded_at"],ticket_count,item["simulated_cost_yuan"],item["model_version"],
                 item["generation_profile"],item["data_fingerprint"],body,_digest(body)))
        return identity

    @staticmethod
    def _items(db):
        rows = db.execute("SELECT * FROM dlt_predictions ORDER BY seq DESC").fetchall()
        evaluations = {}
        revisions = {}
        for row in db.execute("SELECT * FROM dlt_prediction_evaluations ORDER BY seq"):
            result = _decode(row)
            key = row["prediction_id"]
            evaluations[key] = result
            revisions[key] = revisions.get(key, 0) + 1
        items = []
        for row in rows:
            item = _decode(row)
            item["evaluation"] = evaluations.get(item["id"])
            item["evaluation_revision"] = revisions.get(item["id"], 0)
            items.append(item)
        return items

    @staticmethod
    def _summary(items):
        primary = [item for item in items if item["version"] == 1]
        scored = [item for item in primary if item["prospective"] and
                  (item["evaluation"] or {}).get("status") == "matched"]
        strategies = {}
        for strategy in ("balanced", "trend", "explore"):
            hits = [item["evaluation"]["tickets"][index] for item in scored
                    for index, ticket in enumerate(item["tickets"]) if ticket["strategy"] == strategy]
            strategies[strategy] = {"samples": len(hits),
                                    "mean_front_hits": round(sum(t["front_hits"] for t in hits) / len(hits), 4) if hits else None,
                                    "mean_back_hits": round(sum(t["back_hits"] for t in hits) / len(hits), 4) if hits else None}
        groups = {}
        for ticket_count in (3, TICKET_COUNT):
            group = [item for item in scored if len(item["tickets"]) == ticket_count]
            groups[str(ticket_count)] = {
                "ticket_count": ticket_count, "sample_size": len(group),
                "simulated_cost_yuan": sum(item["simulated_cost_yuan"] for item in group),
                "first_or_second_issues": sum(item["evaluation"]["first_or_second"] for item in group),
                "mean_hit_score": round(sum(item["evaluation"]["hit_score"] for item in group) / len(group), 4) if group else None,
                "random_mean_hit_score": round(sum(item["evaluation"]["random_mean_hit_score"] for item in group) / len(group), 4) if group else None,
            }
        return {"record_count": len(items), "issue_count": len(primary),
                "pending_records": sum(item["evaluation"] is None for item in items),
                "backfilled_or_unverified_records": sum(not item["prospective"] for item in items),
                "prospective_evaluated_issues": len(scored),
                "first_or_second_issues": sum(item["evaluation"]["first_or_second"] for item in scored),
                "simulated_cost_yuan": sum(item["simulated_cost_yuan"] for item in scored),
                "portfolio_groups": groups,
                "mean_hit_score": round(sum(item["evaluation"]["hit_score"] for item in scored) / len(scored), 4) if scored else None,
                "random_mean_hit_score": round(sum(item["evaluation"]["random_mean_hit_score"] for item in scored) / len(scored), 4) if scored else None,
                "payout_yuan": None, "net_yuan": None,
                "strategy_hits": strategies,
                "counting_policy": "同一期只统计首版；仅目标日前自动留档且日期一致者进入事前成绩；补录单列"}

    @staticmethod
    def _review(summary):
        group = summary["portfolio_groups"][str(TICKET_COUNT)]
        count = group["sample_size"]
        enough = count >= 30
        return {"version": REVIEW_VERSION, "decision": "offline_validation_required" if enough else "collect_samples",
                "prospective_sample_size": count, "minimum_review_samples": 30,
                "message": ("已可进行独立留出集回测；命中分差不证明高奖级优势，生产策略保持不变。" if enough else
                            f"十注方案事前有效样本 {count}/30 期；旧三注单列，继续积累，不因单期输赢自动调参。"),
                "change_proposal": {"status": "needs_offline_validation" if enough else "waiting_for_samples",
                                    "actions": ["核对开奖源及号码有效性", "保持已设置的每期10注全追加30元预算，不追损加注",
                                                "新策略仅离线验证，按时间划分训练/验证，保留随机基线", "有可复核证据后人工审核再发布新版本"]},
                "auto_code_change": False, "ai_calls": 0,
                "metrics": {"model_mean_hit_score": group["mean_hit_score"],
                            "random_mean_hit_score": group["random_mean_hit_score"],
                            "portfolio_groups": summary["portfolio_groups"],
                            "strategy_hits": summary["strategy_hits"]},
                "metric_definition": "每期取该期全部注数中最高的 3×前区命中+2×后区命中；随机基线为100组相同注数、相同预算方案均值。三注与十注分组，不混合作为十注优势证据。此分数不等于奖金或中奖概率。",
                "scientific_limit": "30期只是启动复盘的最低门槛，远不足以验证一/二等奖概率优势；独立随机开奖无法由历史号码保证预测。"}

    def reconcile(self, draws):
        """免费逐注核对；开奖修正或回滚均追加新修订，重复核对无新增。"""
        actuals = {draw["issue"]: draw for draw in validate_draws(draws)}
        added = 0
        with self._connection(write=True) as db:
            for item in self._items(db):
                actual = actuals.get(item["target_issue"])
                if actual is None:
                    continue
                fingerprint = draws_fingerprint([actual])
                if (item["evaluation"] or {}).get("draw_fingerprint") == fingerprint:
                    continue
                result = {"actual": actual, "draw_fingerprint": fingerprint,
                          "evaluated_at": self.clock().isoformat(), "payout_yuan": None,
                          "status": "matched" if actual["date"] == item["target_date"] else "date_conflict"}
                if result["status"] == "matched":
                    tickets = [_hits(ticket, actual) for ticket in item["tickets"]]
                    result.update(tickets=tickets, first_or_second=any(t["first_prize"] or t["second_prize"] for t in tickets),
                                  hit_score=_score(tickets), random_mean_hit_score=_baseline(actual["issue"], actual, len(item["tickets"])))
                else:
                    result["message"] = "期号相同但日期冲突，暂停计分，请核准；原预测保留。"
                body = _json(result)
                db.execute("""INSERT INTO dlt_prediction_evaluations(prediction_id,revision,draw_issue,
                    draw_fingerprint,status,evaluated_at,body,checksum) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (item["id"],item["evaluation_revision"]+1,actual["issue"],fingerprint,result["status"],
                     result["evaluated_at"],body,_digest(body)))
                added += 1
            items = self._items(db)
            review = self._review(self._summary(items))
            state = _digest(_json([REVIEW_VERSION, [(i["id"], i["evaluation_revision"]) for i in items]]))
            body = _json({**review, "created_at": self.clock().isoformat()})
            db.execute("""INSERT INTO dlt_prediction_reviews(state_hash,review_version,recorded_at,body,checksum)
                VALUES (%s,%s,%s,%s,%s) ON CONFLICT(state_hash) DO NOTHING""",
                (state,REVIEW_VERSION,json.loads(body)["created_at"],body,_digest(body)))
        return {"new_evaluations": added, "review": review}

    def snapshot(self, *, page=1, page_size=10):
        """只读接口：不创建目录/数据库，不核对、不生成、不联网。"""
        if page < 1 or not 1 <= page_size <= 100:
            raise ValueError("页码至少为1，每页1至100条")
        with self._connection() as db:
            items = self._items(db)
            row = db.execute("SELECT * FROM dlt_prediction_reviews ORDER BY seq DESC LIMIT 1").fetchone()
            saved_review = _decode(row) if row else None
            if saved_review and saved_review.get("version") != REVIEW_VERSION:
                saved_review = None
        summary = self._summary(items)
        start = (page - 1) * page_size
        return {"items": items[start:start + page_size], "total": len(items), "page": page,
                "page_size": page_size, "total_pages": max(1, (len(items) + page_size - 1) // page_size),
                "summary": summary, "review": saved_review or self._review(summary), "notice": NOTICE}
