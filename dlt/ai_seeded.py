"""AI 十组号码转为平滑先验，再由系统重新采样、评分和选择十注。"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from statistics import mean

from .ai import AISelectionError
from .coverage import validate_ticket_portfolio
from .data import draws_fingerprint, validate_combination


REFERENCE_VERSION = "ai-seed-prior-v1"
AI_PRIOR_SHARE = 0.25
LAPLACE_ALPHA = 1
HISTORY_LIMIT = 200


def validate_seeds(value):
    """只接受十个合法且不同前区的完整号码；不修补缺失或越界号码。"""
    if not isinstance(value, list) or len(value) != 10:
        raise AISelectionError("AI 必须返回恰好10组参考号码")
    result = []
    for item in value:
        if not isinstance(item, dict):
            raise AISelectionError("AI 参考号码结构无效")
        normalized = {}
        for area, count in (("front", 5), ("back", 2)):
            numbers = item.get(area)
            if not isinstance(numbers, list) or len(numbers) != count:
                raise AISelectionError("AI 每组必须包含前区5个、后区2个号码")
            if any(not (type(n) is int or (isinstance(n, str) and n.isascii() and n.isdigit() and 1 <= len(n) <= 2)) for n in numbers):
                raise AISelectionError("AI 号码必须是整数或一至两位数字字符串")
            normalized[area] = sorted(f"{int(n):02d}" for n in numbers)
        try:
            result.append(validate_combination(normalized))
        except ValueError as exc:
            raise AISelectionError("AI 参考号码存在越界或同区重复") from exc
    if len({tuple(item["front"]) for item in result}) != 10:
        raise AISelectionError("AI 十组前区组合必须互不相同")
    return result


def build_seed_reference(seeds):
    """仅从合法号码计算审计字段；不保存任何模型自由文本或供应商原文。"""
    normalized = validate_seeds(seeds)
    counts, priors = {}, {}
    for area, maximum, total in (("front", 35, 50), ("back", 12, 20)):
        observed = Counter(n for item in normalized for n in item[area])
        counts[area] = {f"{n:02d}": observed[f"{n:02d}"] for n in range(1, maximum + 1)}
        priors[area] = {n: (count + LAPLACE_ALPHA) / (total + maximum * LAPLACE_ALPHA)
                        for n, count in counts[area].items()}
    canonical = sorted(normalized, key=lambda item: (item["front"], item["back"]))
    digest = hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"version": REFERENCE_VERSION, "seeds": normalized, "frequencies": counts,
            "priors": priors, "sampling_share": AI_PRIOR_SHARE,
            "laplace_alpha": LAPLACE_ALPHA, "digest": digest}


def mix_sampling_weights(historical, prior):
    """两部分分别归一化后混合，确保25%指分布质量而非不同量纲的原始分。"""
    total = sum(historical.values())
    return {n: (1 - AI_PRIOR_SHARE) * score / total + AI_PRIOR_SHARE * prior[n]
            for n, score in historical.items()}


def generate_ai_seeded(draws, *, ai_selector, candidate_count, profile):
    # 延迟调用自 predictor 的分支，以下私有统计工具不触发外部请求。
    from .predictor import (AI_SEEDED_VERSION, _area_features, _candidate_pool, _factor_scores,
                            _minmax, _select_diverse, _selection_plan, _strategy_scores,
                            _structure_profile, _structure_summary, next_draw_identity)
    if ai_selector is None or not callable(getattr(ai_selector, "predict_seeds", None)):
        raise AISelectionError("AI先验模式需要已启用且支持十组号码生成的AI客户端")
    latest = draws[0]
    target_issue, target_date = next_draw_identity(latest["issue"], latest["date"])
    request = {"task": "先提供10组参考号码，系统将转换为权重并重新生成最终十注",
               "target_issue": target_issue, "target_date": target_date,
               "known_history": draws[:HISTORY_LIMIT], "history_count_sent": min(len(draws), HISTORY_LIMIT),
               "constraints": {"seed_count": 10, "front": {"count": 5, "minimum": 1, "maximum": 35},
                               "back": {"count": 2, "minimum": 1, "maximum": 12}, "unique_front_combinations": 10},
               "notice": "仅使用给出的已知历史；参考号码不是开奖结果，不代表概率优势或实际购买。"}
    try:
        response = ai_selector.predict_seeds(request)
    except AISelectionError:
        raise
    except Exception as exc:
        raise AISelectionError("AI 十组参考号码请求失败") from exc
    reference = build_seed_reference(response.get("seeds") if isinstance(response, dict) else None)
    front_features = _area_features(draws, "front", 35)
    back_features = _area_features(draws, "back", 12)
    structure = _structure_profile(draws)
    fingerprint = draws_fingerprint(draws)
    pools = {}
    for strategy in ("balanced", "trend", "explore"):
        sampling = {area: mix_sampling_weights(_strategy_scores(features, strategy), reference["priors"][area])
                    for area, features in (("front", front_features), ("back", back_features))}
        pools[strategy] = _candidate_pool(strategy, target_issue, front_features, back_features, structure,
                                          candidate_count, sampling_weights=sampling,
                                          seed_salt=f"{AI_SEEDED_VERSION}:{reference['digest']}:{fingerprint}")
        scores = _minmax({str(i): item["raw_score"] for i, item in enumerate(pools[strategy])})
        for i, item in enumerate(pools[strategy]):
            item["statistical_score"] = scores[str(i)]
            item["raw_score"] = scores[str(i)]
    selected, tickets = [], []
    labels = {"balanced": "均衡", "trend": "趋势", "explore": "探索"}
    for _, strategy in _selection_plan(10):
        item = _select_diverse(pools[strategy], selected)
        factors = _factor_scores(item, front_features, back_features, selected)
        factors.pop("divination", None)
        factors["ai_reference"] = round(100 * mean(reference["frequencies"][area][n] / 10
                                                   for area in ("front", "back") for n in item[area]))
        tickets.append({"strategy": strategy, "label": labels[strategy], "front": item["front"], "back": item["back"],
                        "score": round(100 * item["statistical_score"]), "score_label": "统计排序分",
                        "score_detail": "AI先验参与采样", "statistical_score": round(100 * item["statistical_score"], 2),
                        "factors": factors, "candidate_rank": next(i for i, value in enumerate(pools[strategy], 1) if value is item),
                        "selection_source": "ai_prior_system", "additional": True,
                        "note": "AI参考权重生成候选 · 系统统计与差异筛选"})
        selected.append(item)
    front_gaps = sorted(front_features, key=lambda n: front_features[n]["gap_periods"], reverse=True)
    back_gaps = sorted(back_features, key=lambda n: back_features[n]["gap_periods"], reverse=True)
    return {"model_version": AI_SEEDED_VERSION, "generation_profile": profile, "data_fingerprint": fingerprint,
            "target_issue": target_issue, "target_date": target_date, "based_on_issue": latest["issue"],
            "based_on_date": latest["date"], "history_count": len(draws), "selection_objective": "top_prize",
            "portfolio": validate_ticket_portfolio(tickets), "recommendations": tickets, "ai_seed": reference,
            "methodology": {"policy": "ai_seeded", "history_used": len(draws), "frequency_windows": [30, 100, 300],
                            "structure_sample_size": structure["sample_size"], "structure_summary": _structure_summary(structure),
                            "candidate_pool_size": {s:len(pool) for s,pool in pools.items()},
                            "ai_history_count": request["history_count_sent"],
                            "sampling_weights": {"statistics": 1 - AI_PRIOR_SHARE, "ai_prior": AI_PRIOR_SHARE},
                            "score_weights": {"statistics": 1.0},
                            "ai_role": "AI先提供十组，按前后区频次加一平滑；系统按75%统计与25%AI先验重新采样，再按统计分及差异选择4/3/3十注。",
                            "scientific_limit": "权重是候选采样偏好，不是真实开奖概率，未经验证能提高中奖率。"},
            "ai": {"enabled": True, "used": True, "required": True, "stage": "seed_prior", "status": "seeded",
                   "model": str(getattr(ai_selector, "model", "已配置模型"))[:200],
                   "message": "AI十组已校验；参考权重由系统重新生成最终十注"},
            "signals": {"hot_front_30": sorted(front_features, key=lambda n: front_features[n]["freq30"], reverse=True)[:3],
                        "front_largest_gap": {"number":front_gaps[0],"periods":int(front_features[front_gaps[0]]["gap_periods"])},
                        "back_largest_gap": {"number":back_gaps[0],"periods":int(back_features[back_gaps[0]]["gap_periods"])}},
            "risk_notice": "AI参考权重、统计分和增加注数都不保证中奖；十注全追加共30元。"}
