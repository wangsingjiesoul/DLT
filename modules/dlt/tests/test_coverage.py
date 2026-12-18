"""精确覆盖测试：独立于历史样本和模型排序。"""

import unittest
from copy import deepcopy
from fractions import Fraction

from modules.dlt.backend.coverage import TOTAL_OUTCOMES, portfolio_coverage, validate_three_ticket_portfolio


TICKETS = [
    {"front": ["01", "02", "03", "04", "05"], "back": ["01", "02"]},
    {"front": ["01", "02", "03", "04", "06"], "back": ["01", "02"]},
    {"front": ["01", "02", "03", "04", "07"], "back": ["01", "02"]},
]


class CoverageTests(unittest.TestCase):
    def test_single_ticket_exact_probabilities(self):
        value = portfolio_coverage(TICKETS[:1])
        self.assertEqual(TOTAL_OUTCOMES, 21_425_712)
        for key, count in (("first_prize", 1), ("second_prize", 20), ("first_or_second_prize", 21)):
            self.assertEqual(value[key]["favorable_outcomes"], count)
            self.assertEqual(Fraction(value[key]["fraction"]), Fraction(count, TOTAL_OUTCOMES))

    def test_three_different_fronts_reach_maximum_even_with_partial_overlap(self):
        value = validate_three_ticket_portfolio(TICKETS)
        self.assertEqual(value["first_prize"]["fraction"], "1/7141904")
        self.assertEqual(value["first_or_second_prize"]["fraction"], "3/1020272")
        self.assertEqual(value["second_prize"]["favorable_outcomes"], 60)
        self.assertEqual(value["first_or_second_prize"]["favorable_outcomes"], 63)
        self.assertEqual(value["duplicate_coverage_outcomes"], 0)
        self.assertEqual(value["coverage_efficiency"], 1)
        self.assertEqual(value["basic_cost_yuan"], 6)
        self.assertTrue(value["additional_enabled"])
        self.assertEqual(value["additional_cost_yuan"], 3)
        self.assertEqual(value["cost_per_ticket_yuan"], 3)
        self.assertEqual(value["total_cost_yuan"], 9)

    def test_additional_changes_cost_only_not_probability_or_coverage(self):
        basic = portfolio_coverage(TICKETS)
        additional = portfolio_coverage(TICKETS, additional=True)
        self.assertEqual(basic["basic_cost_yuan"], additional["basic_cost_yuan"])
        self.assertFalse(basic["additional_enabled"])
        self.assertEqual(basic["additional_cost_yuan"], 0)
        self.assertEqual(basic["cost_per_ticket_yuan"], 2)
        self.assertEqual(basic["total_cost_yuan"], 6)
        for key in ("first_prize", "second_prize", "first_or_second_prize", "coverage_efficiency", "duplicate_coverage_outcomes"):
            self.assertEqual(basic[key], additional[key])
        single = portfolio_coverage(TICKETS[:1], additional=True)
        self.assertEqual(single["total_cost_yuan"], 3)
        with self.assertRaises(ValueError):
            portfolio_coverage(TICKETS, additional="false")

    def test_identical_tickets_do_not_triple_probability(self):
        value = portfolio_coverage([TICKETS[0]] * 3)
        self.assertEqual(value["unique_tickets"], 1)
        self.assertEqual(value["first_or_second_prize"]["favorable_outcomes"], 21)
        self.assertEqual(value["duplicate_coverage_outcomes"], 42)

    def test_same_front_with_different_backs_uses_union(self):
        tickets = [deepcopy(TICKETS[0]), deepcopy(TICKETS[0])]
        tickets[1]["back"] = ["01", "03"]
        value = portfolio_coverage(tickets)
        self.assertEqual(value["first_prize"]["favorable_outcomes"], 2)
        self.assertEqual(value["second_prize"]["favorable_outcomes"], 30)
        # 两个开奖结果会同时有一等奖和二等奖，合计是并集而不是 2+30。
        self.assertEqual(value["first_or_second_prize"]["favorable_outcomes"], 30)

    def test_back_selection_does_not_change_maximum_for_distinct_fronts(self):
        tickets = deepcopy(TICKETS)
        tickets[1]["back"] = ["03", "12"]
        tickets[2]["back"] = ["07", "10"]
        self.assertEqual(portfolio_coverage(tickets), portfolio_coverage(TICKETS))

    def test_illegal_numbers_and_non_three_ticket_portfolios_are_rejected(self):
        for tickets in ([], TICKETS[:2], [TICKETS[0]] * 3):
            with self.assertRaises(ValueError):
                validate_three_ticket_portfolio(tickets)
        illegal = deepcopy(TICKETS)
        illegal[0]["front"] = ["01"] * 5
        with self.assertRaises(ValueError):
            portfolio_coverage(illegal)
