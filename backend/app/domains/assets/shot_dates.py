from __future__ import annotations

from typing import TypedDict


class MaterializedShotDateFields(TypedDict):
    shot_date: str | None
    shot_year: str | None
    shot_month: str | None
    shot_day: str | None


def materialized_shot_date_fields(shot_at: str | None) -> MaterializedShotDateFields:
    if not shot_at:
        return _empty()
    text = str(shot_at).strip()
    if len(text) < 10:
        return _empty()
    date_text = text[:10].replace(":", "-")
    year, month, day = date_text[:4], date_text[5:7], date_text[8:10]
    if not (_digits(year, 4) and _digits(month, 2) and _digits(day, 2)):
        return _empty()
    if date_text[4] != "-" or date_text[7] != "-":
        return _empty()
    return {
        "shot_date": date_text,
        "shot_year": year,
        "shot_month": month,
        "shot_day": day,
    }


def _digits(value: str, length: int) -> bool:
    return len(value) == length and value.isdigit()


def _empty() -> MaterializedShotDateFields:
    return {"shot_date": None, "shot_year": None, "shot_month": None, "shot_day": None}


__all__ = ["MaterializedShotDateFields", "materialized_shot_date_fields"]
