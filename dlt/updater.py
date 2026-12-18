"""从历史开奖表格增量更新大乐透数据。"""

from __future__ import annotations

import html
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .database import read_state, save_draws
from .data import ISSUE_RE, load_draws, validate_draw, validate_draws, write_json_atomic


# 当前数据源是第三方历史页面，不是中国体育彩票官方 API；写入前必须严格校验。
HISTORY_URL = "https://datachart.500.com/dlt/history/newinc/history.php?start={start}&end=99999"
MAX_RESPONSE_BYTES = 2_000_000


class UpdateError(RuntimeError):
    """外部数据获取或解析失败。"""


def _plain_text(fragment: str) -> str:
    """移除简单 HTML 标签，并把 &nbsp; 等实体还原为普通文本。"""
    return html.unescape(re.sub(r"<[^>]+>", "", fragment)).strip()


def parse_history_html(document: str) -> list[dict[str, Any]]:
    """解析 500 历史表格；只接收满足大乐透字段约束的行。"""
    rows: list[dict[str, Any]] = []
    for row_html in re.findall(r"<tr\b[^>]*>(.*?)</tr>", document, flags=re.IGNORECASE | re.DOTALL):
        # 页面在真实数据行前保留了一个注释掉的 <td>，必须先移除注释，
        # 否则正则会把注释内容误判为第一列期号。
        row_html = re.sub(r"<!--.*?-->", "", row_html, flags=re.DOTALL)
        cells = re.findall(r"<td\b([^>]*)>(.*?)</td>", row_html, flags=re.IGNORECASE | re.DOTALL)
        if not cells:
            continue
        values = [_plain_text(content) for _attributes, content in cells]
        if not values or not ISSUE_RE.fullmatch(values[0]):
            continue
        front = [
            _plain_text(content)
            for attributes, content in cells
            if re.search(r'class=["\'][^"\']*\bcfont2\b', attributes, flags=re.IGNORECASE)
        ]
        back = [
            _plain_text(content)
            for attributes, content in cells
            if re.search(r'class=["\'][^"\']*\bcfont4\b', attributes, flags=re.IGNORECASE)
        ]
        draw_date = next((value for value in reversed(values) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value)), None)
        if draw_date is None:
            raise UpdateError("开奖行缺少日期，拒绝不完整更新")
        try:
            rows.append(validate_draw({"issue": values[0], "date": draw_date, "front": front, "back": back}))
        except ValueError as exc:
            raise UpdateError("开奖行号码不合法，拒绝跳过缺期记录") from exc
    return validate_draws(rows) if rows else []


def merge_draws(existing: list[dict[str, Any]], incoming: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按期号合并新旧记录；同一期的新记录会覆盖旧记录，然后整体复核。"""
    merged = {draw["issue"]: draw for draw in existing}
    merged.update({draw["issue"]: draw for draw in incoming})
    return validate_draws(list(merged.values()))


def _decode_response(response: Any, payload: bytes) -> str:
    """优先使用响应声明的编码，并兼容常见中文页面编码。"""
    charset = None
    headers = getattr(response, "headers", None)
    if headers is not None and hasattr(headers, "get_content_charset"):
        charset = headers.get_content_charset()
    for encoding in (charset, "gb18030", "utf-8"):
        if not encoding:
            continue
        try:
            return payload.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            pass
    raise UpdateError("无法识别历史数据页面编码")


def fetch_history(start_issue: str, *, opener: Callable[..., Any] = urlopen, timeout: int = 25) -> list[dict[str, Any]]:
    """从指定期号开始获取历史页面，并限制等待时间和最大响应体。"""
    if not ISSUE_RE.fullmatch(start_issue):
        raise UpdateError("起始期号格式无效")
    request = Request(
        HISTORY_URL.format(start=start_issue),
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; DLTDataBot/0.2; +https://github.com/wangsingjiesoul/DLT)",
            "Referer": "https://datachart.500.com/dlt/history/history.shtml",
            "Accept": "text/html,application/xhtml+xml",
        },
        method="GET",
    )
    try:
        with opener(request, timeout=timeout) as response:
            payload = response.read(MAX_RESPONSE_BYTES + 1)
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise UpdateError(f"获取历史数据失败: {exc}") from exc
    if len(payload) > MAX_RESPONSE_BYTES:
        raise UpdateError("历史数据响应超过大小限制")
    draws = parse_history_html(_decode_response(response, payload))
    if not draws:
        raise UpdateError("历史数据页面中没有解析到有效大乐透记录")
    return draws


def update_data(path: str | Path, *, opener: Callable[..., Any] = urlopen) -> dict[str, Any]:
    """新增和同一期修正都原子落盘；相同内容不触碰文件。"""
    data_path = Path(path)
    existing = load_draws(data_path)
    # 重叠复核最近 20 期，不再只抓最后一期；人工核准记录不能被远程静默覆盖。
    incoming = fetch_history(existing[min(19, len(existing) - 1)]["issue"], opener=opener)
    today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    if any(row["date"] > today or row["issue"][:2] != row["date"][2:4] for row in incoming):
        raise UpdateError("开奖源含未来日期或期号年份不一致，已拒绝更新")
    manual_path = data_path.with_name("manual_draws.json")
    manual = read_state(manual_path)
    for draw in incoming:
        if draw["issue"] in manual and manual[draw["issue"]] != draw:
            raise UpdateError("远程开奖与人工核准记录冲突，已保留原数据，请手动核对")
    merged = merge_draws(existing, incoming)
    added = len(merged) - len(existing)
    existing_by_issue = {draw["issue"]: draw for draw in existing}
    updated = sum(
        draw["issue"] in existing_by_issue and draw != existing_by_issue[draw["issue"]]
        for draw in merged
    )
    if added or updated:
        save_draws(incoming)
    return {
        "added": added,
        "updated": updated,
        "total": len(merged),
        "latest_issue": merged[0]["issue"],
        "latest_date": merged[0]["date"],
        "draws": merged,
    }


def add_manual_draw(path: str | Path, draw: dict[str, Any], *, confirm_replace=False) -> dict[str, Any]:
    """管理员录入已核实开奖；只保存数据，不生成、不付费、不调用通知接口。"""
    draw = validate_draw(draw)
    today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    if draw["date"] > today or draw["issue"][:2] != draw["date"][2:4] or draw["issue"][2:] == "000":
        raise ValueError("开奖日期不能在未来，期号年份须与日期一致且序号不能为 000")
    data_path = Path(path)
    existing = load_draws(data_path)
    previous = next((row for row in existing if row["issue"] == draw["issue"]), None)
    if previous is not None and previous != draw and not confirm_replace:
        raise ValueError("该期记录已存在；修改号码前须勾选确认覆盖")
    merged = merge_draws(existing, [draw])
    manual_path = data_path.with_name("manual_draws.json")
    manual = read_state(manual_path)
    manual[draw["issue"]] = draw
    save_draws([draw], manual=True)
    return draw

