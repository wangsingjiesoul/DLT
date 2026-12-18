# Ten-Ticket Black-Box Research Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build an isolated, no-paid-AI walk-forward experiment that compares ten distinct DLT tickets with the current three-ticket control and random baselines.

**Architecture:** Add a research-only module that prepares every round from the known historical prefix, deterministically selects ten tickets from the same 54 visible candidates, commits them before revealing the next draw, and writes auditable JSON/JSONL/Markdown artifacts. Production prediction, cache, journal, notifications, and web output remain unchanged.

**Tech Stack:** Python standard library, existing DLT candidate generation, divination scoring, coverage probability, and walk-forward evaluation helpers; unittest/pytest-compatible tests.

---

### Task 1: Define ten-ticket constraints and deterministic selectors

**Files:**
- Create: `dlt/ten_ticket_blackbox.py`
- Test: `tests/test_ten_ticket_blackbox.py`

**Step 1: Write failing tests**

- Verify each ten-ticket scheme returns exactly ten legal tickets.
- Verify full tickets and front combinations are unique.
- Verify repeated calls with the same known history are identical.
- Verify the current three-ticket control remains exactly three tickets.

**Step 2: Run tests and confirm failure**

Run: `python -m unittest tests.test_ten_ticket_blackbox -v`

Expected: FAIL because `dlt.ten_ticket_blackbox` does not exist.

**Step 3: Implement minimal preparation logic**

- Reuse the existing three strategy candidate pools and 90/10 hybrid scores.
- Build four schemes: `hybrid_ranked_10`, `coverage_greedy_10`, `random_same_pool_10`, and `uniform_random_10`.
- Keep `current_three_control` as a cost-different reference, not as an equal-budget competitor.
- Use only known history, target identity, and deterministic seeds; never accept the actual target draw in a selector.

**Step 4: Run focused tests**

Run: `python -m unittest tests.test_ten_ticket_blackbox -v`

Expected: selector tests PASS.

### Task 2: Add blind walk-forward execution and exact probability summary

**Files:**
- Modify: `dlt/ten_ticket_blackbox.py`
- Test: `tests/test_ten_ticket_blackbox.py`

**Step 1: Write failing execution tests**

- Verify each round is trained only on rows older than its actual draw.
- Verify ten-ticket evaluations use denominators 50 front numbers, 20 back numbers, and 70 combined numbers.
- Verify exact first-prize coverage is 10 outcomes and first-or-second coverage is 210 outcomes when front combinations are unique.
- Verify the three-ticket control retains 3 and 63 outcomes respectively.

**Step 2: Implement runner and summaries**

- Write `protocol.json`, `source_draws.json`, `rounds.jsonl`, `summary.json`, and `REPORT.md` to a new output directory.
- Aggregate first/second-prize hits, front/back hit rates, best complete-ticket hit pairs, and hit-pair distributions.
- State that historical zero jackpots are expected and cannot validate a predictive advantage.

**Step 3: Run focused tests**

Run: `python -m unittest tests.test_ten_ticket_blackbox -v`

Expected: all focused tests PASS.

### Task 3: Add a safe local command and run the experiment

**Files:**
- Create: `scripts/run_ten_ticket_blackbox.py`
- Modify: `README.md`

**Step 1: Add the command**

- Accept output directory, rounds, and candidate count.
- Load local data only; do not load `.env`, call AI, send notifications, update production data, or start services.

**Step 2: Run verification**

Run: `python scripts/run_ten_ticket_blackbox.py --output outputs/ten-ticket-blackbox-20261107-v1 --rounds 300 --candidates 250`

Expected: completes with a JSON summary and research artifacts.

**Step 3: Run regression tests**

Run: `python -m unittest discover -s tests -v`

Expected: all Python tests PASS.

Run: `node --test tests/test_frontend.js`

Expected: all frontend tests PASS.

Run: `git diff --check`

Expected: no whitespace errors.

### Task 4: Interpret without promotion

**Files:**
- Generated: `outputs/ten-ticket-blackbox-20261107-v1/REPORT.md`

**Step 1: Compare schemes**

- Compare ten-ticket methods only against ten-ticket random controls for empirical hit metrics.
- Compare ten tickets with three tickets only for exact coverage and cost multiplier.

**Step 2: State the decision boundary**

- Do not replace production unless a future pre-registered test demonstrates a stable equal-budget advantage.
- Regardless of rankings, report that ten distinct tickets improve first-prize probability exactly 10/3 over three distinct tickets because they buy 10/3 as many combinations.

