"""投注组合的精确高奖级覆盖；历史评分不参与概率计算。"""

from __future__ import annotations

from collections import defaultdict
from fractions import Fraction
from itertools import combinations
from math import comb
from typing import Any

from .data import validate_combination


TOTAL_OUTCOMES = comb(35, 5) * comb(12, 2)
BACK_OUTCOMES = tuple(combinations((f"{number:02d}" for number in range(1, 13)), 2))
TICKET_COUNT = 10
BASIC_PRICE_YUAN = 2
ADDITIONAL_PRICE_YUAN = 1


def _probability(favorable: int) -> dict[str, Any]:
    """保留精确分子/分母；one_in 仅用于页面近似表达。"""
    exact = Fraction(favorable, TOTAL_OUTCOMES)
    return {
        "favorable_outcomes": favorable,
        "total_outcomes": TOTAL_OUTCOMES,
        "numerator": exact.numerator,
        "denominator": exact.denominator,
        "fraction": str(exact),
        "probability": float(exact),
        "one_in": TOTAL_OUTCOMES / favorable if favorable else None,
    }


def portfolio_coverage(tickets: list[dict[str, Any]], *, additional: bool = False) -> dict[str, Any]:
    """计算至少一注中一/二等奖的事件并集，可正确识别重复覆盖。

    一等奖要求 5+2，二等奖要求 5+1。不同前区的全中事件互斥；相同
    前区下必须枚举 66 种后区，不能把各注概率直接相加。一等与二等事件
    也可能重叠（不同票分别获奖），合计概率同样按并集计算。
    additional 表示每注均追加：只影响成本与奖金资格，不改变覆盖概率。
    """
    if not isinstance(tickets, list) or not tickets:
        raise ValueError("投注组合必须是非空列表")
    if not isinstance(additional, bool):
        raise ValueError("追加标记必须是布尔值")
    normalized = [validate_combination(ticket) for ticket in tickets]
    grouped: dict[tuple[str, ...], list[set[str]]] = defaultdict(list)
    for ticket in normalized:
        grouped[tuple(ticket["front"])].append(set(ticket["back"]))
    first = second = either = 0
    for backs in grouped.values():
        for draw_back in BACK_OUTCOMES:
            hits = [len(back.intersection(draw_back)) for back in backs]
            has_first, has_second = 2 in hits, 1 in hits
            first += has_first
            second += has_second
            either += has_first or has_second
    # 每注最多覆盖 1 个一等奖结果和 20 个二等奖结果。
    maximum = len(normalized) * 21
    price = BASIC_PRICE_YUAN + (ADDITIONAL_PRICE_YUAN if additional else 0)
    return {
        "ticket_count": len(normalized),
        "basic_cost_yuan": len(normalized) * BASIC_PRICE_YUAN,
        "additional_enabled": additional,
        "additional_cost_yuan": len(normalized) * ADDITIONAL_PRICE_YUAN if additional else 0,
        "cost_per_ticket_yuan": price,
        "total_cost_yuan": len(normalized) * price,
        "unique_tickets": len({tuple(t["front"] + t["back"]) for t in normalized}),
        "unique_front_combinations": len(grouped),
        "first_prize": _probability(first),
        "second_prize": _probability(second),
        "first_or_second_prize": _probability(either),
        "coverage_efficiency": either / maximum,
        "duplicate_coverage_outcomes": maximum - either,
        "assumption": "公平独立开奖；一等奖 5+2，二等奖 5+1；概率指至少一注获该奖级。基本投注每注 2 元，追加每注另加 1 元；追加不改变中奖概率，奖金按当期开奖规则结算。",
    }


def validate_ticket_count(count: int) -> int:
    if type(count) is not int or count not in (3, TICKET_COUNT):
        raise ValueError("方案注数必须为 3（历史研究）或 10（当前方案）")
    return count


def validate_ticket_portfolio(tickets: list[dict[str, Any]], *, expected_count: int = TICKET_COUNT) -> dict[str, Any]:
    """固定预算、每注追加；前区组合互异时高奖级事件覆盖无重复。"""
    validate_ticket_count(expected_count)
    if not isinstance(tickets, list) or len(tickets) != expected_count:
        raise ValueError(f"高奖级覆盖方案必须包含 {expected_count} 注")
    portfolio = portfolio_coverage(tickets, additional=True)
    if portfolio["unique_front_combinations"] != expected_count:
        raise ValueError(f"{expected_count} 注前区组合必须互不相同")
    return portfolio


def validate_three_ticket_portfolio(tickets: list[dict[str, Any]]) -> dict[str, Any]:
    """冻结的历史三注接口，供旧记录和三注离线研究使用。"""
    return validate_ticket_portfolio(tickets, expected_count=3)
