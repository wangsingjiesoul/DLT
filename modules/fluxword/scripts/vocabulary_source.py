"""Pure vocabulary import normalization and SQL export helpers; no file database."""
import json
import unicodedata

def normalize_word(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).split()).lower()


def parse_book(records: list) -> tuple[list[dict], dict]:
    """按规范词条合并一本书的重复行，保留全部不同释义及首次出现顺序。"""
    words: dict[str, dict] = {}
    rejected = []
    duplicate_rows = 0
    for position, record in enumerate(records, 1):
        display = record.get("word") if isinstance(record, dict) else None
        if not isinstance(display, str):
            rejected.append({"row": position, "reason": "missing_word"})
            continue
        display = " ".join(unicodedata.normalize("NFC", display).split())
        normalized = normalize_word(display)
        if not normalized or len(display) > 160 or len(normalized) > 160 or "\0" in display:
            rejected.append({"row": position, "word": display, "reason": "invalid_word"})
            continue
        translations, parts = [], []
        for item in record.get("translations", []):
            if not isinstance(item, dict) or not isinstance(item.get("translation"), str):
                continue
            meaning = item["translation"].strip()
            part = str(item.get("type") or "").strip()
            if meaning and "\0" not in meaning and "\0" not in part:
                translations.append(f"{part.rstrip('.')}. {meaning}" if part else meaning)
                if part:
                    parts.append(part)
        translations = list(dict.fromkeys(translations))
        if not translations:
            rejected.append({"row": position, "word": display, "reason": "missing_meaning"})
            continue
        if normalized in words:
            duplicate_rows += 1
            entry = words[normalized]
            entry["meanings"] = list(dict.fromkeys(entry["meanings"] + translations))
            entry["parts"] = list(dict.fromkeys(entry["parts"] + parts))
        else:
            words[normalized] = {"word": display, "normalized_word": normalized,
                                 "sort_order": position, "meanings": translations,
                                 "parts": list(dict.fromkeys(parts))}
    result = []
    for entry in words.values():
        pos = "; ".join(entry.pop("parts")) or None
        if pos is not None and len(pos) > 64:
            # 完整词性信息已包含于释义，不截断成错误词性。
            pos = None
        meanings = entry.pop("meanings")
        result.append({**entry, "meaning_zh": "；".join(meanings), "pos": pos})
    return result, {"read": len(records), "valid_rows": len(records) - len(rejected),
                    "unique_words": len(result), "duplicate_rows": duplicate_rows,
                    "rejected_count": len(rejected), "rejected": rejected}


def sql_literal(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return json.dumps(value, allow_nan=False)
    if isinstance(value, (dict, list)):
        return sql_literal(json.dumps(value, ensure_ascii=False, allow_nan=False)) + "::jsonb"
    if "\0" in str(value):
        raise ValueError("PostgreSQL 文本不支持 NUL 字符")
    return "'" + str(value).replace("'", "''") + "'"
