"""上海黄金交易所 Au99.99 连续交易时段，统一按北京时间计算。"""

from datetime import date, datetime, time, timedelta, timezone


BEIJING = timezone(timedelta(hours=8))
# 上金所 2026 全年公告：https://www.sge.com.cn/jjsnotice/10007108
# 不套用国务院调休工作日：交易所周六、周日仍然休市。
SGE_HOLIDAYS = {
    2026: (
        (date(2026, 1, 1), date(2026, 1, 3)),
        (date(2026, 2, 15), date(2026, 2, 23)),
        (date(2026, 4, 4), date(2026, 4, 6)),
        (date(2026, 5, 1), date(2026, 5, 5)),
        (date(2026, 6, 19), date(2026, 6, 21)),
        (date(2026, 9, 25), date(2026, 9, 27)),
        (date(2026, 10, 1), date(2026, 10, 7)),
    ),
}


def _is_trading_day(day):
    # 尚未录入的年份至少过滤固定法定休市日；其余假期由本场新鲜报价检查兜底。
    fixed_holiday = (day.month, day.day) in {(1, 1), (5, 1), (10, 1), (10, 2), (10, 3)}
    return (day.weekday() < 5 and not fixed_holiday
            and not any(start <= day <= end for start, end in SGE_HOLIDAYS.get(day.year, ())))


def _has_night_session(day):
    # 夜盘归属下一个交易日。节前夜盘停开；正常周五夜盘归属周一。
    following = day + timedelta(days=3 if day.weekday() == 4 else 1)
    return _is_trading_day(day) and _is_trading_day(following)


def domestic_session_start(now):
    """正在交易时返回本场开盘时间；休市返回 None。收盘端点不包含在内。"""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("交易时间必须包含时区")
    local = now.astimezone(BEIJING)
    day, minute = local.date(), local.hour * 60 + local.minute
    if 9 * 60 <= minute < 15 * 60 + 30 and _is_trading_day(day):
        # 2019-06-10 起午间连续交易，不排除 11:30–13:30。
        return datetime.combine(day, time(9), BEIJING)
    if minute >= 20 * 60 and _has_night_session(day):
        return datetime.combine(day, time(20), BEIJING)
    previous = day - timedelta(days=1)
    if minute < 2 * 60 + 30 and _has_night_session(previous):
        return datetime.combine(previous, time(20), BEIJING)
    return None
