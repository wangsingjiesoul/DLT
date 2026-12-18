"""完整、隔离的预测测试样本；不读取真实 runtime 或配置。"""


def make_prediction():
    return {"target_issue": "26122", "target_date": "2026-10-26",
            "based_on_issue": "26121", "based_on_date": "2026-10-24",
            "model_version": "fixture-v1", "ai": {"used": False},
            "recommendations": [
                {"front": ["01", "02", "03", "04", "05"], "back": ["01", "02"]},
                {"front": ["06", "07", "08", "09", "10"], "back": ["03", "04"]},
                {"front": ["11", "12", "13", "14", "15"], "back": ["05", "06"]}]}


def history_rows(count=330):
    import random
    from datetime import date,timedelta
    rng=random.Random(8841)
    dates=[]; d=date(2024,1,1)
    while len(dates)<count:
        if d.weekday() in {0,2,5}: dates.append(d)
        d+=timedelta(days=1)
    counters={}; rows=[]
    for d in dates:
        counters[d.year]=counters.get(d.year,0)+1
        rows.append({"issue":f"{d.year%100:02d}{counters[d.year]:03d}","date":d.isoformat(),
                     "front":[f"{n:02d}" for n in sorted(rng.sample(range(1,36),5))],
                     "back":[f"{n:02d}" for n in sorted(rng.sample(range(1,13),2))]})
    return list(reversed(rows))
