"""Check measurement identities before using a reported scalar."""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

CONTROLS = ("dataset", "split", "model", "budget", "protocol")
_UNIT = r"%p|%|ms/query|ms|s|GB|MB|tokens?|USD|달러"
_SCALAR = re.compile(rf"([+-]?\d{{1,15}}(?:\.\d{{1,12}})?)\s*({_UNIT})?")
_HEADER = re.compile(rf"[\[(]\s*({_UNIT}|초|밀리초|토큰|\$)\s*[\])]")
_UNITS = {"달러": "USD", "$": "USD", "초": "s", "밀리초": "ms", "토큰": "tokens", "token": "tokens"}
_UNKNOWN = frozenset(
    {
        "",
        "unknown",
        "na",
        "none",
        "null",
        "미상",
        "미확인",
        "불명",
        "미제공",
        "미기재",
        "알수없음",
        "모름",
        "없음",
        "unspecified",
        "notreported",
        "notavailable",
        "notapplicable",
        "notspecified",
        "notprovided",
        "tbd",
        "missing",
        "nr",
    }
)


def unknown(value: str | None) -> bool:
    if value in ("%", "$"):
        return False
    return not value or re.sub(r"[\W_]+", "", value.casefold()) in _UNKNOWN


def measurement(value: str, column: str) -> tuple[str | None, str | None]:
    parsed = _SCALAR.fullmatch(value)
    if not parsed:
        return None, None
    header_units = [_UNITS.get(u, u) for u in _HEADER.findall(column)]
    unit = _UNITS.get(parsed[2], parsed[2])
    if len(header_units) > 1 or (header_units and unit and header_units[0] != unit):
        raise ValueError("표의 열과 셀에 표시된 단위가 일치하지 않습니다.")
    return parsed[1], unit or (header_units[0] if header_units else None)


def matches_statement(text: str, source: dict[str, Any]) -> bool:
    """Only accept the same row, column and scalar as the complete claim."""
    row, col = source["row"], source["column"]
    statement = " ".join(text.split()).removesuffix(".").removesuffix("이다")
    if not statement.startswith(row):
        return False
    tail = statement[len(row) :]
    if not tail.startswith(("의 ", " ", ": ")):
        return False
    tail = tail.removeprefix("의").removeprefix(":").strip()
    scored = re.fullmatch(r"(?:achieved|achieves|scored|scores) (.+)", tail)
    if scored and scored[1].endswith(" " + col):
        value = scored[1][: -(len(col) + 1)]
    elif tail.startswith(col):
        tail = tail[len(col) :]
        if source.get("question_type") or col.casefold() in ("accuracy", "정확도"):
            tail = tail.removeprefix(" 정확도")
        m = re.fullmatch(r"(?:은|는|:| =| is| equals)?\s+(.+)", tail)
        if not m:
            return False
        value = m[1]
    else:
        return False
    try:
        expected, unit = measurement(source["value"], col)
        actual, claim_unit = measurement(value, "")
    except ValueError:
        return False
    return (
        expected is not None
        and actual is not None
        and Decimal(expected) == Decimal(actual)
        and unit == claim_unit
    )


def metric_direction(column: str) -> str | None:
    if ("↑" in column) != ("↓" in column):
        return "higher" if "↑" in column else "lower"
    higher = re.search(
        r"\b(?:accuracy|f1|recall|precision|ndcg|auc|bleu|throughput)\b|정확도|재현율|정밀도|처리량",
        column,
        re.I,
    )
    lower = re.search(
        r"\b(?:latency|cost|loss|error rate|perplexity|rmse|mae|wer|runtime|elapsed time)\b"
        r"|지연|비용|손실|오류율|처리\s*시간|응답\s*시간",
        column,
        re.I,
    )
    if bool(higher) == bool(lower):
        return None
    return "higher" if higher else "lower"
