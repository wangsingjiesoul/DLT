"""基于历史统计生成可解释、可复现的大乐透候选组合。"""

from __future__ import annotations

import hashlib
import math
import random
from collections import Counter
from datetime import date, timedelta
from statistics import mean, pstdev
from typing import Any

from .ai import AISelectionError
from .coverage import ADDITIONAL_PRICE_YUAN, BASIC_PRICE_YUAN, TICKET_COUNT, validate_ticket_count, validate_ticket_portfolio
from .data import draws_fingerprint, validate_combination, validate_draws



# The sampling salt stays stable to preserve current AI-seeded results.
MODEL_VERSION = "three-ticket-top-prize-v4"
AI_SEEDED_VERSION = "ai-seeded-ten-ticket-v1"
BETTING_PROFILE = "additional-all-v1"
DRAW_WEEKDAYS = {0, 2, 5}
def _selection_plan(ticket_count: int) -> list[tuple[str, str]]:
    """三种策略轮转，十注配额为均衡4、趋势3、探索3。"""
    validate_ticket_count(ticket_count)
    strategies = ("balanced", "trend", "explore")
    return [(strategies[index % 3] + (f":{index // 3 + 1}" if index >= 3 else ""), strategies[index % 3])
            for index in range(ticket_count)]


def next_draw_identity(latest_issue: str, latest_date: str) -> tuple[str, str]:
    """根据最近期开奖日推算下一开奖日，并在跨年时把期号重置为 001。"""
    current_date = date.fromisoformat(latest_date)
    next_date = current_date + timedelta(days=1)
    while next_date.weekday() not in DRAW_WEEKDAYS:
        next_date += timedelta(days=1)
    if next_date.year != current_date.year:
        next_issue = f"{next_date.year % 100:02d}001"
    else:
        next_issue = f"{int(latest_issue) + 1:05d}"
    return next_issue, next_date.isoformat()


def _minmax(values: dict[str, float]) -> dict[str, float]:
    """把一组不同量纲的数值线性缩放到 0～1，便于加权。"""
    low, high = min(values.values()), max(values.values())
    if math.isclose(low, high):
        return {key: 0.5 for key in values}
    return {key: (value - low) / (high - low) for key, value in values.items()}


def _area_features(draws: list[dict[str, Any]], area: str, maximum: int) -> dict[str, dict[str, float]]:
    """为前区或后区每个号码计算频率、遗漏和时间衰减热度。"""
    numbers = [f"{number:02d}" for number in range(1, maximum + 1)]
    frequency: dict[int, dict[str, float]] = {}
    for window in (30, 100, 300):
        # 三个窗口分别观察短期、中期和较长期分布。
        counter = Counter(number for draw in draws[:window] for number in draw[area])
        frequency[window] = _minmax({number: float(counter[number]) for number in numbers})

    gaps = {
        number: float(next((index for index, draw in enumerate(draws) if number in draw[area]), len(draws)))
        for number in numbers
    }
    gap_score = _minmax({number: min(value, 40.0) for number, value in gaps.items()})
    decay = {}
    for number in numbers:
        # 越新的开奖权重越大；55 是平滑速度，不代表任何概率定律。
        decay[number] = sum(math.exp(-index / 55.0) for index, draw in enumerate(draws[:300]) if number in draw[area])
    decay_score = _minmax(decay)

    return {
        number: {
            "freq30": frequency[30][number],
            "freq100": frequency[100][number],
            "freq300": frequency[300][number],
            "gap": gap_score[number],
            "gap_periods": gaps[number],
            "decay": decay_score[number],
        }
        for number in numbers
    }


def _strategy_scores(features: dict[str, dict[str, float]], strategy: str) -> dict[str, float]:
    """按策略给单个号码打权重；权重只用于抽样，不是中奖概率。"""
    scores = {}
    for number, item in features.items():
        if strategy == "trend":
            score = 0.46 * item["freq30"] + 0.32 * item["freq100"] + 0.22 * item["decay"]
        elif strategy == "explore":
            score = 0.44 * item["gap"] + 0.24 * item["freq300"] + 0.18 * item["decay"] + 0.14 * (1 - item["freq30"])
        else:
            score = (
                0.22 * item["freq30"]
                + 0.23 * item["freq100"]
                + 0.20 * item["freq300"]
                + 0.23 * item["decay"]
                + 0.12 * item["gap"]
            )
        scores[number] = max(score, 0.001)
    return scores


def _weighted_sample(rng: random.Random, scores: dict[str, float], count: int) -> list[str]:
    """无放回加权抽样：一个号码在同一区域内最多出现一次。"""
    available = list(scores)
    result: list[str] = []
    for _ in range(count):
        weights = [scores[number] for number in available]
        selected = rng.choices(available, weights=weights, k=1)[0]
        result.append(selected)
        available.remove(selected)
    return sorted(result)


def _structure_values(front: list[str], back: list[str]) -> dict[str, Any]:
    """把一注号码转换成可与历史开奖比较的组合结构。"""
    front_values = [int(number) for number in front]
    back_values = [int(number) for number in back]
    return {
        "front_sum": sum(front_values),
        "front_span": max(front_values) - min(front_values),
        "front_odd_count": sum(number % 2 for number in front_values),
        "front_zones": (
            sum(1 <= number <= 12 for number in front_values),
            sum(13 <= number <= 24 for number in front_values),
            sum(25 <= number <= 35 for number in front_values),
        ),
        "front_consecutive_pairs": sum(
            right - left == 1 for left, right in zip(front_values, front_values[1:])
        ),
        "back_gap": abs(back_values[1] - back_values[0]),
    }


def _structure_profile(draws: list[dict[str, Any]], limit: int = 1_000) -> dict[str, Any]:
    """从最近历史中学习常见结构，替代写死的和值、跨度和奇偶经验值。"""
    rows = [_structure_values(draw["front"], draw["back"]) for draw in draws[:limit]]
    numeric_keys = ("front_sum", "front_span", "back_gap")
    categorical_keys = ("front_odd_count", "front_zones", "front_consecutive_pairs")
    return {
        "sample_size": len(rows),
        "numeric": {
            key: {
                "mean": mean(float(row[key]) for row in rows),
                "stdev": max(1.0, pstdev(float(row[key]) for row in rows)),
            }
            for key in numeric_keys
        },
        "categorical": {key: Counter(row[key] for row in rows) for key in categorical_keys},
    }


def _structure_score(front: list[str], back: list[str], profile: dict[str, Any]) -> float:
    """按历史中结构的常见程度评分；它用于覆盖设计，不代表单注概率更高。"""
    values = _structure_values(front, back)
    scores: list[float] = []
    for key, summary in profile["numeric"].items():
        z_score = (float(values[key]) - summary["mean"]) / summary["stdev"]
        scores.append(math.exp(-0.5 * z_score * z_score))
    for key, counter in profile["categorical"].items():
        # 加 1 平滑避免历史中暂未出现的结构直接得到 0 分。
        scores.append((counter[values[key]] + 1) / (max(counter.values()) + 1))
    return mean(scores)


def _structure_summary(profile: dict[str, Any]) -> dict[str, Any]:
    """生成可序列化摘要，供 AI 和页面解释使用，不暴露整份原始历史。"""
    categorical = profile["categorical"]
    zone_mode = categorical["front_zones"].most_common(1)[0][0]
    return {
        "sample_size": profile["sample_size"],
        "front_sum_mean": round(profile["numeric"]["front_sum"]["mean"], 2),
        "front_sum_stdev": round(profile["numeric"]["front_sum"]["stdev"], 2),
        "front_span_mean": round(profile["numeric"]["front_span"]["mean"], 2),
        "back_gap_mean": round(profile["numeric"]["back_gap"]["mean"], 2),
        "common_odd_count": categorical["front_odd_count"].most_common(1)[0][0],
        "common_zone_pattern": list(zone_mode),
        "common_consecutive_pairs": categorical["front_consecutive_pairs"].most_common(1)[0][0],
    }


def _candidate_pool(
    strategy: str,
    target_issue: str,
    front_features: dict[str, dict[str, float]],
    back_features: dict[str, dict[str, float]],
    structure_profile: dict[str, Any],
    candidate_count: int,
    *,
    sampling_weights: dict[str, dict[str, float]] | None = None,
    seed_salt: str = "",
) -> list[dict[str, Any]]:
    """用固定种子生成可复现候选池，再按号码权重和结构分排序。"""
    # 固定种子让同一期、同一版本、同一策略的结果可复现，方便测试和排错。
    seed_material = f"{MODEL_VERSION}:{target_issue}:{strategy}" + (f":{seed_salt}" if seed_salt else "")
    seed = int(hashlib.sha256(seed_material.encode()).hexdigest()[:16], 16)
    rng = random.Random(seed)
    front_scores = _strategy_scores(front_features, strategy)
    back_scores = _strategy_scores(back_features, strategy)
    candidates: dict[tuple[str, ...], dict[str, Any]] = {}
    for _ in range(max(candidate_count, 100)):
        front = _weighted_sample(rng, sampling_weights["front"] if sampling_weights else front_scores, 5)
        back = _weighted_sample(rng, sampling_weights["back"] if sampling_weights else back_scores, 2)
        key = tuple(front + back)
        structure = _structure_score(front, back, structure_profile)
        number_score = mean([front_scores[number] for number in front] + [back_scores[number] for number in back])
        raw_score = number_score * 0.68 + structure * 0.32
        candidates[key] = {
            "front": front,
            "back": back,
            "raw_score": raw_score,
            "structure": structure,
            "structure_values": _structure_values(front, back),
        }
    return sorted(candidates.values(), key=lambda item: item["raw_score"], reverse=True)


def _select_diverse(pool: list[dict[str, Any]], selected: list[dict[str, Any]]) -> dict[str, Any]:
    """先保证前区组合不同，再用描述性分数和重合惩罚作次级排序。"""
    used_fronts = {tuple(previous["front"]) for previous in selected}
    eligible = [item for item in pool if tuple(item["front"]) not in used_fronts]
    if not eligible:
        raise ValueError("候选池不足以提供足够的不同前区组合")

    def adjusted(item: dict[str, Any]) -> float:
        penalty = 0.0
        for previous in selected:
            penalty += 0.055 * len(set(item["front"]) & set(previous["front"]))
            penalty += 0.045 * len(set(item["back"]) & set(previous["back"]))
        return item["raw_score"] - penalty

    return max(eligible[: max(80, len(pool) // 5)], key=adjusted)


def _factor_scores(item: dict[str, Any], front_features: dict[str, dict[str, float]], back_features: dict[str, dict[str, float]], selected: list[dict[str, Any]]) -> dict[str, int]:
    """把内部浮点特征转换为页面展示使用的 0～100 整数分。"""
    features = [front_features[number] for number in item["front"]] + [back_features[number] for number in item["back"]]
    trend = round(100 * mean((feature["freq30"] + feature["freq100"] + feature["decay"]) / 3 for feature in features))
    gap = round(100 * mean(feature["gap"] for feature in features))
    structure = round(100 * item["structure"])
    if not selected:
        diversity = 100
    else:
        overlap = max(
            len(set(item["front"]) & set(previous["front"])) + len(set(item["back"]) & set(previous["back"]))
            for previous in selected
        )
        diversity = max(0, 100 - overlap * 16)
    divination = round(100 * float(item.get("divination_score", 0.5)))
    return {"trend": trend, "gap": gap, "structure": structure, "diversity": diversity,
            "divination": divination}


def prediction_profile(ai_selector=None, ai_required=False, *, model_policy="ai_seeded", ticket_count=10,
                       candidate_policy="ranked", selection_policy="greedy"):
    if model_policy!="ai_seeded" or ticket_count!=10 or candidate_policy!="ranked" or selection_policy!="greedy":
        raise ValueError("旧策略已移除；当前固定使用 AI 先验十注")
    profile=str(getattr(ai_selector,"profile_id","unconfigured"))[:80]
    return f"{AI_SEEDED_VERSION}:{profile}:{BETTING_PROFILE}:tickets-10:prior25-laplace1-history200"


def generate_prediction(draws, *, candidate_count=5000, ai_selector=None, ai_required=True,
                        model_policy="ai_seeded", ticket_count=10):
    from .ai_seeded import generate_ai_seeded
    profile=prediction_profile(ai_selector,True,model_policy=model_policy,ticket_count=ticket_count)
    normalized=validate_draws(draws)
    return generate_ai_seeded(normalized,ai_selector=ai_selector,candidate_count=candidate_count,profile=profile)
