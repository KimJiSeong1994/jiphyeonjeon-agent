"""Seal a local study and check two independent reviews before any CSV export."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import secrets
import unicodedata
from pathlib import Path

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
_SCORE = re.compile(r"(?:0(?:\.[0-9]{1,12})?|1(?:\.0{1,12})?)")


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _fields(row, names):
    _require(type(row) is dict and set(row) == set(names.split()), "필드 구성을 확인하세요.")


def _unique(pairs):
    result = dict(pairs)
    _require(len(result) == len(pairs), "중복 JSON 필드가 있습니다.")
    return result


def _read(path):
    with path.open("rb") as stream:
        raw = stream.read(2_097_153)
    _require(len(raw) <= 2_097_152, "JSON 파일은 2 MiB 이내여야 합니다.")
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)


def _write(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def _digest(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _valid(value, size):
    if not (
        isinstance(value, str) and value.strip() and value.isprintable() and len(value) <= size
    ):
        return False
    label = unicodedata.normalize("NFKC", value).lstrip()
    return bool(label) and label[0] not in "=+-@" and bool(re.search(r"[^\W_]", label))


def _identifier(value):
    _require(isinstance(value, str) and _ID.fullmatch(value), "영숫자 가명 ID를 확인하세요.")
    return value.casefold()


def _validate(study):
    _fields(study, "kind approved deidentified documents questions")
    _require(study["kind"] in ("researcher", "synthetic"), "자료 유형을 확인하세요.")
    _require(
        study["approved"] is True and study["deidentified"] is True,
        "사용 승인과 비식별화 확인이 필요합니다.",
    )
    for name, minimum, key, text, limit, fields in (
        ("documents", 5, "doc_id", "text", 2000, "doc_id text source_ref"),
        (
            "questions",
            2,
            "query_id",
            "query",
            300,
            "query_id query author_id expected_id route_score",
        ),
    ):
        rows = study[name]
        _require(
            isinstance(rows, list) and minimum <= len(rows) <= 100,
            f"{name} 항목은 {minimum}~100개여야 합니다.",
        )
        ids, labels = set(), set()
        for n, row in enumerate(rows, 1):
            _fields(row, fields)
            ident = _identifier(row[key])
            _require(_valid(row[text], limit), f"{name} {n}행의 내용과 길이를 확인하세요.")
            label = " ".join(unicodedata.normalize("NFKC", row[text]).casefold().split())
            if key == "query_id":
                label = label.rstrip(" ?!.。…")
                _identifier(row["author_id"])
                _require(
                    isinstance(row["route_score"], str) and _SCORE.fullmatch(row["route_score"]),
                    "분류 점수는 0~1 범위의 문자열이어야 합니다.",
                )
            else:
                _require(_valid(row["source_ref"], 300), "공개 출처 표시가 필요합니다.")
            _require(ident not in ids and label not in labels, f"{name} {n}행 ID 또는 내용 중복")
            labels.add(label)
            ids.add(ident)
    documents = {d["doc_id"] for d in study["documents"]}
    for q in study["questions"]:
        _require(
            isinstance(q["expected_id"], str) and q["expected_id"] in documents,
            "지정 문헌이 누락되었습니다.",
        )


def _blind(study, identity):
    return {
        "study_id": identity,
        "kind": study["kind"],
        "documents": study["documents"],
        "questions": [{"query_id": q["query_id"], "query": q["query"]} for q in study["questions"]],
    }


def pack(source, output):
    study = _read(source)
    _validate(study)
    rng = secrets.SystemRandom()
    rng.shuffle(study["documents"])
    rng.shuffle(study["questions"])
    mapping = {}
    for n, doc in enumerate(study["documents"], 1):
        alias = f"D{n:03}"
        mapping[doc["doc_id"]] = alias
        doc["doc_id"] = alias
    # Only the private pack carries stable query IDs, needed for the server's
    # overlap checks across development and evaluation cohorts.
    study["query_ids"] = {}
    for n, q in enumerate(study["questions"], 1):
        alias = f"Q{n:03}"
        study["query_ids"][alias] = q["query_id"]
        q.update(query_id=alias, expected_id=mapping[q["expected_id"]])
    identity = _digest(study)
    template = {
        "study_id": identity,
        "kind": study["kind"],
        "reviewer_id": "",
        "rows": [
            dict(query_id=q["query_id"], doc_id="", status="", evidence_ref="")
            for q in study["questions"]
        ],
    }
    output.mkdir(mode=0o700, parents=True)
    _write(output / "private.json", study)
    _write(output / "blind.json", _blind(study, identity))
    for letter in ("a", "b"):
        _write(output / f"review-{letter}.json", template)


def _review(path, study, identity):
    review = _read(path)
    _fields(review, "study_id kind reviewer_id rows")
    _require(
        review["kind"] == study["kind"] and review["study_id"] == identity,
        "평가 자료와 검토지가 일치하지 않습니다.",
    )
    allowed = {q["query_id"] for q in study["questions"]}
    rows = {}
    _require(
        isinstance(review["rows"], list) and len(review["rows"]) <= len(allowed),
        "검토 행 수를 확인하세요.",
    )
    for row in review["rows"]:
        _fields(row, "query_id doc_id status evidence_ref")
        qid = row["query_id"]
        _require(
            all(isinstance(v, str) for v in row.values()) and qid in allowed and qid not in rows,
            "잘못된 검토 행 또는 중복 문항입니다.",
        )
        rows[qid] = row
    reviewer = review["reviewer_id"]
    return (_identifier(reviewer) if reviewer != "" else ""), rows


def _write_csv(path, rows, fields):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def finalize(folder, first, second, output):
    study = _read(folder / "private.json")
    identity = _digest(study)
    _require(isinstance(study, dict), "검토 묶음을 확인하세요.")
    query_ids = study.pop("query_ids", None)
    _validate(study)
    _require(
        isinstance(query_ids, dict)
        and set(query_ids) == {q["query_id"] for q in study["questions"]}
        and len({_identifier(q) for q in query_ids.values()}) == len(query_ids),
        "문항 ID 대응표를 확인하세요.",
    )
    _require(_read(folder / "blind.json") == _blind(study, identity), "봉인된 자료가 변경됐습니다.")
    a, left = _review(first, study, identity)
    b, right = _review(second, study, identity)
    human = study["kind"] == "researcher"
    required = "reviewed" if human else "synthetic"
    blocked = {}
    for q in study["questions"]:
        key = q["query_id"]
        reasons = []
        if not a or not b:
            reasons.append("missing_reviewer")
        elif a == b or _identifier(q["author_id"]) in (a, b):
            reasons.append("reviewer_conflict")
        lrow, rrow = left.get(key), right.get(key)
        if not lrow or not rrow:
            reasons.append("missing")
        else:
            if any(r["status"] != required for r in (lrow, rrow)):
                reasons.append("uncertain_or_unreviewed")
            if any(not _valid(r["evidence_ref"], 300) for r in (lrow, rrow)):
                reasons.append("missing_or_invalid_evidence")
            if lrow["doc_id"] != rrow["doc_id"]:
                reasons.append("disagreement")
            elif lrow["doc_id"] != q["expected_id"]:
                reasons.append("target_mismatch")
        if reasons:
            blocked[key] = reasons
    total = len(study["questions"])
    export = human and not blocked
    output.mkdir(mode=0o700, parents=True)
    if export:
        _write_csv(output / "corpus.csv", study["documents"], ["doc_id", "text"])
        _write_csv(
            output / "queries.csv",
            ({**q, "query_id": query_ids[q["query_id"]]} for q in study["questions"]),
            ["query_id", "query", "expected_id", "route_score"],
        )
    _write(
        output / "report.json",
        dict(
            study_id=identity,
            kind=study["kind"],
            total=total,
            agreed=total - len(blocked),
            blocked=blocked,
            exported=export,
        ),
    )
    return 2 if blocked else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    for name, keys in [("pack", "source output"), ("finalize", "folder first second output")]:
        cmd = modes.add_parser(name)
        for key in keys.split():
            cmd.add_argument(key, type=Path)
    args = vars(parser.parse_args())
    action = args.pop("action")
    try:
        if action == "pack":
            pack(**args)
            print("검토자에게 blind.json과 각자의 빈 검토지만 전달하세요.")
            return 0
        status = finalize(**args)
        report = _read(args["output"] / "report.json")
        print(
            f"{report['kind']} · 확인 {report['agreed']}/{report['total']} · "
            + ("CSV 생성" if report["exported"] else "CSV 미생성 · report.json 확인")
        )
        return status
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError):
        parser.error("입력 JSON과 새 출력 폴더 경로를 확인하세요. 기존 폴더는 사용할 수 없습니다.")
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
