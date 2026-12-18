"""本项目聊天中曾明确给出的号码；仅显式补录，不伪造事前生成时间。"""

def import_chat_history(journal, draws):
    cases = [
        ("26123", "2026-10-28", "26122", "2026-10-26", [
            ("03 10 14 21 25", "01 04"), ("06 11 15 26 33", "04 09"), ("02 05 13 23 28", "05 10")]),
        ("26125", "2026-11-02", "26123", "2026-10-28", [
            ("03 10 14 19 26", "01 04"), ("06 11 18 21 33", "07 09"), ("05 12 23 29 34", "05 10")]),
    ]
    ids = []
    for target, target_date, basis, basis_date, tickets in cases:
        prediction = {"target_issue": target, "target_date": target_date,
                      "based_on_issue": basis, "based_on_date": basis_date,
                      "model_version": "three-ticket-top-prize-v3",
                      "generation_profile": "chat-statistical-import",
                      # 26123未保留原训练摘要，不用今天的历史数据倒造当时指纹。
                      "data_fingerprint": "ef5d72c7c20f9586a450e1d12348b9659d0215a2474e18ec65ed03fe8f54b45a" if target == "26125" else "",
                      "ai": {"used": False},
                      "recommendations": [{"front": front.split(), "back": back.split()}
                                          for front, back in tickets]}
        ids.append(journal.record(prediction, origin="chat_import"))
    return ids
