"""Build and audit the offline index from published posts in one local Git tree."""

from __future__ import annotations

import argparse
import io
import json
import re
import subprocess
import tarfile
from collections import Counter
from math import comb
from pathlib import Path
from typing import Any

DEST = Path(__file__).resolve().parents[1] / "src/jiphyeonjeon_mcp/review_index.json"
PIN = "d4502eaf861e171f75655a9fe740c474821fd5ef"
ARXIV = re.compile(r"(?:arxiv:\s*|arxiv\.org/(?:abs|pdf|html)/)(\d{4}\.\d{4,5}(?:v\d+)?)", re.I)
CITE = re.compile(
    r"^\[([^\]]{1,150})\]\((https://arxiv\.org/pdf/\d{4}\.\d{4,5}(?:v\d+)?(?:\.pdf)?#page=\d+)\)"
)
SOURCE = re.compile(
    r"https://(?:arxiv\.org/(?:abs|pdf|html)/|doi\.org/|aclanthology\.org/|"
    r"proceedings\.(?:mlr\.press|neurips\.cc)/|openreview\.net/(?:pdf|forum)\?id=|"
    r"openaccess\.thecvf\.com/|dl\.acm\.org/doi/|[a-z0-9-]+\.github\.io/)[a-zA-Z0-9.%/#=?+&_-]+"
)
DOI = re.compile(r"(?:doi:\s*|doi\.org/)(10\.\d{4,9}/[\w./-]+)", re.I)
CONTROL_KEYS = {"dataset", "split", "model", "budget", "protocol"}
HINTS = {
    "dataset": r"데이터셋|벤치마크|dataset|benchmark",
    "split": r"시험 집합|테스트셋|검증셋|분할|test set|validation|split",
    "model": r"기반 모델|모델 크기|backbone|GPT-|Llama|Qwen|Gemma|BERT",
    "budget": r"토큰|GPU|훈련량|예산|tokens?|FLOPs?|A100|H100",
    "protocol": r"평가 지표|평가 기준|평가 방법|평가 방식|프로토콜|protocol|metric",
    "limitations": r"한계|제약|주의점|불명확|명시하지|재현하지|limitation",
}
HEAD = re.compile(r"^\*\*(?:Paper|논문|원문|검토 기준|출처|Source):\*\*", re.I)
MARKER = re.compile(r"(?i)(?:Table|표|Figure|그림)\s*(?:[A-Z]\.)?\d+(?:[.–-]\d+)?\b")
SEP = re.compile(r"\s*\|(?:\s*:?-{3,}:?\s*\|){2,}\s*")
VALUE = re.compile(r"[+-]?\d+(?:\.\d+)?(?:\s*(?:%p|%|ms|s|MB|GB|tokens?|달러))?")


DECIMAL = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
PAIRED = re.compile(r"([+-]?\d+(?:\.\d+)?)\s+/\s+([+-]?\d+(?:\.\d+)?)")
SPREAD = re.compile(rf"([+−-]?{DECIMAL})\s*±\s*({DECIMAL})")
FOOTNOTE = re.compile(rf"([+−-]?{DECIMAL}%?)([†‡*]+)")
RANGE = re.compile(rf"\[\s*[−-]?{DECIMAL}\s*,\s*[−-]?{DECIMAL}\s*\]")
NUMBER = re.compile(rf"[+−-]?{DECIMAL}(?:달러|µs|μs|ms|%p|%|MB|GB|초)?")
PLANNING = re.compile(r"constructed planning values|실측 검증이 필요.*계획값", re.I)


def _kind(raw: str) -> str | None:
    if PAIRED.fullmatch(raw):
        return "paired"
    if SPREAD.fullmatch(raw):
        return "uncertainty"
    if FOOTNOTE.fullmatch(raw):
        return "footnote"
    if RANGE.fullmatch(raw):
        return "interval"
    if VALUE.fullmatch(raw):
        return "scalar"
    if NUMBER.fullmatch(raw):
        return "formatted"
    return None


def _line_keys(rows: list[list[str]], line: int) -> tuple[list[list[str]], dict[str, str]]:
    """Preserve source cells, including blanks. A pointer is only a reading hint."""
    keyed = []
    previous = ""
    hints = {}
    for i, row in enumerate(rows, start=line + 2):
        key = f"L{i}"
        if row[0]:
            previous = key
        else:
            hints[key] = previous
        keyed.append([key, *row])
    return keyed, hints


def _cells(line: str) -> list[str]:
    # A trailing asterisk is a footnote, not emphasis. Empty positions matter.
    return [
        re.sub(r"^\*\*([^*]+)\*\*$", r"\1", s.strip())
        for s in line.strip().removeprefix("|").removesuffix("|").split("|")
    ]


def _lines(text: str) -> list[str]:
    result = []
    fence = None
    for line in text.splitlines():
        if fence:
            if re.fullmatch(rf"\s*{re.escape(fence[0])}{{{len(fence)},}}\s*", line):
                fence = None
            result.append("")
        elif match := re.match(r"^\s*(\x60{3,}|~{3,})", line):
            fence = match[1]
            result.append("")
        else:
            result.append(line)
    return result


def tables(body: str, skips: Counter[str] | None = None) -> list[dict[str, Any]]:
    """Keep all addressable numeric tables, including late appendices."""
    lines = _lines(body)
    result = []
    if skips is None:
        skips = Counter()
    for i, line in enumerate(lines):
        if not i or not SEP.fullmatch(line):
            continue
        header = _cells(lines[i - 1])
        end = i + 1
        while end < len(lines) and "|" in lines[end] and lines[end].strip():
            end += 1
        raw = lines[i + 1 : end]
        rows = [_cells(s) for s in raw]
        if (
            not rows
            or not lines[i - 1].strip().startswith("|")
            or not all(header)
            or len(header) != len(_cells(line))
            or len(set(header)) != len(header)
            or any("\\|" in s or "<br" in s.lower() for s in [lines[i - 1], *raw])
            or any(len(r) != len(header) for r in rows)
            or not rows[0][0]
        ):
            skips["ambiguous_layout"] += 1
            continue
        grouped = not all(r[0] for r in rows) or len({r[0] for r in rows}) != len(rows)
        if grouped and (len(header) < 3 or "review_line" in header or not all(r[1] for r in rows)):
            skips["ambiguous_layout"] += 1
            continue
        kinds = Counter(kind for r in rows for v in r[1:] if (kind := _kind(v)))
        if not kinds:
            skips["no_supported_value"] += 1
            continue
        if (
            len(rows) > 100
            or len(header) > 32
            or any(len(v) > 160 for v in header)
            or any(len(r[0]) > 160 for r in rows)
            or sum(map(len, raw)) > 20000
            or any(len(v) > 500 for r in rows for v in r)
        ):
            skips["oversize"] += 1
            continue
        following = next(
            (j for j in range(end, min(end + 3, len(lines))) if lines[j].strip()), None
        )
        cite = CITE.match(lines[following]) if following is not None else None
        anchors = []
        for j in (*range(max(0, i - 5), i - 1), *range(end, min(end + 3, len(lines)))):
            if lines[j].lstrip().startswith("|"):
                continue
            refs = MARKER.findall(lines[j])
            if refs:
                anchors.append({"line": j + 1, "mentions": refs[:4]})
        layout = {}
        if grouped:
            rows, hints = _line_keys(rows, i)
            header = ["review_line", *header]
            layout = {"addressing": "source_line", "continuations": hints}
        table = {
            **layout,
            "value_kinds": dict(kinds),
            "line": i,
            "end_line": end,
            "header": header,
            "rows": rows,
            "grade": "editorial_only",
        }
        if cite:
            table.update(citation=cite[1], url=cite[2], citation_line=following + 1)
        if anchors:
            table["nearby_references"] = anchors
        result.append(table)
    return result


# These are navigation hints from editorial text. Never fill a comparison
# control from a keyword, even if it occurs on the same line as a number.
TERMS = {
    "dataset": re.compile(
        r"(?<![\w-])(?:[A-Za-z]{2,}(?:QA|Bench)|[A-Za-z]+(?-i:Eval|Arena|World)"
        r"|MuSiQue|2Wiki(?:MultiHopQA)?|MultiHop-RAG|MMLU(?:-Pro)?|Cora|CiteSeer"
        r"|Pubmed|ogbn-[a-z]+|WebQSP|GSM8K|LoCoMo|BFCL(?: V3)?|ImageNet|SQuAD"
        r"|NQ|WikiText-?\d*|ToolSandbox|PopQA|WMT|HotpotQA|PIQA|AIME(?: 20\d\d)?"
        r"|C-Eval|BBH|MATH500|ARC-challenge|HellaSwag|HELMET|RULER|WinoGrande"
        r"|HumanEval|LiveCodeBench|SimpleQA|SemEval|CNN/Daily Mail)(?![a-zA-Z])",
        re.I | re.ASCII,
    ),
    "model": re.compile(
        r"(?<![\w-])(?:GPT-[\w.-]+|Llama[ -]?[\d.]+(?:-[\w.-]+)?|Qwen[\d.]*-[\w.-]+"
        r"|Gemma[\d.]*-[\w.-]+|(?:BERT|DeBERTa|RoBERTa)(?!\w)(?:-(?:base|large))?"
        r"|T5-XXL|[0-9]+(?:\.\d+)?[BM] (?:parameters|파라미터))",
        re.I | re.ASCII,
    ),
    "budget": re.compile(
        r"(?<!\w)(?:\d+\s*[x×]\s*)?(?:A100|V100|H100|A6000|TPU[vV]\d|RTX [0-9]+)"
        r"|(?:\d[\d,]*(?:\.\d+)?[KkMBT]?\s*(?:토큰|tokens?|GFLOPs?|TFLOPs?|GPU-hours?)"
        r"|top[- ]?\d+)",
        re.I,
    ),
    "split": re.compile(
        r"\b(?:test_normal|cross-split|self-excluded|held-out|validation|dev set"
        r"|test set|train split)\b|(?:시험|검증|평가|학습|테스트)\s*(?:세트|셋|집합|분할)",
        re.I,
    ),
    "metric": re.compile(
        r"\b(?:PPL|R@\d+|F1|Recall(?:@\d+)?|Precision|MRR|Hits?@\d+|NDCG(?:@\d+)?"
        r"|BLEU(?:-\d)?|ROUGE-[\dL]|MAE|RMSE|AUC|accuracy|EM|pass@\d+)\b"
        r"|정확도|재현율|정밀도|지연시간",
        re.I | re.ASCII,
    ),
}


def _terms(lines: list[str]) -> dict[str, dict[str, int]]:
    result = {}
    for key, pattern in TERMS.items():
        terms = {}
        for number, line in enumerate(lines, 1):
            if line.lstrip().startswith("!["):
                continue
            line = re.sub(r"https?://[^\s)]+", "", line)
            for match in pattern.finditer(line):
                token = match[0].rstrip(".")
                if len(token) <= 60 and token.casefold() not in {t.casefold() for t in terms}:
                    terms.setdefault(token, number)
                if len(terms) >= 8:
                    break
            if len(terms) >= 8:
                break
        if terms:
            result[key] = terms
    return result


# Short, line-addressed reading aids from the public editorial review.
# These do not participate in any numeric comparison.
PASSAGE_HINTS = {
    "limitations": re.compile(
        r"한계|주의할|실패|단정할 수 없|일반화하|미확인|제약|limitation", re.I
    ),
    "method": re.compile(r"방법론|설계|제안|핵심 아이디어|작동 원리|접근법|알고리즘|method", re.I),
    "evaluation": re.compile(r"실험|결과|평가|벤치마크|데이터셋|evaluation|results", re.I),
    "question": re.compile(r"연구 질문|문제의식|연구 목표|무엇을|어떻게|왜 |question", re.I),
}


def passages(text: str, *, include_text: bool = True) -> list[dict[str, Any]]:
    """Select one locatable passage per kind. Never cite another paragraph's source."""
    lines = _lines(text)
    candidates: list[tuple[int, int, str, str, str]] = []
    section = ""
    for line_no, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith(("!", "[!", "<", ">")):
            continue
        if line.startswith("#"):
            section = line.lstrip("# ").strip()[:120]
            if re.match(r"^(?:\d+\.? )?(?:references|참고\s*문헌)\b", section, re.I):
                break
            if include_text:
                continue
        if not include_text and not line.startswith("#"):
            continue
        if HEAD.match(line) or SEP.fullmatch(line) or line.startswith(("[^", "*그림", "*Figure")):
            continue
        label = ""
        if line.startswith("|"):
            cells = _cells(line)
            if len(cells) != 2 or len(cells[1]) < 25:
                continue
            label, line = cells
        links = SOURCE.findall(line)
        plain = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line).strip()
        plain = re.sub(r"https?://\S+", "", plain).replace("**", "").strip(" >|-*")
        if re.match(r"^(?:공개 |원논문 )?(?:Figure|그림|Table|표)\s*\d+[.: —]", plain, re.I):
            continue
        if len(plain) < 20 or (include_text and not re.search(r"[가-힣]", plain)):
            continue
        # Korean prose often has inline references such as "Fig. 2, pp. 9–10".
        sentence = re.split(r"(?<=[가-힣][.!?])\s+", plain)
        for kind, pattern in PASSAGE_HINTS.items():
            score = (8 if pattern.search(label) else 0) + (4 if pattern.search(section) else 0)
            matching = next((s for s in sentence if len(s) > 20 and pattern.search(s)), None)
            if matching:
                score += 3
            if not score:
                continue
            excerpt = matching or sentence[0]
            if len(excerpt) < 20:
                excerpt = plain
            if len(excerpt) > 300:
                excerpt = excerpt[:297].rsplit(" ", 1)[0] + "…"
            if links:
                score += 1
            candidates.append((-score, line_no, kind, section, excerpt))
        if not candidates:
            candidates.append((1, line_no, "overview", section, plain[:300]))
    records = []
    used = set()
    for _, line_no, kind, section, excerpt in sorted(candidates):
        if line_no in used or any(r["kind"] == kind for r in records):
            continue
        if kind == "overview" and records:
            continue
        used.add(line_no)
        refs = SOURCE.findall(lines[line_no - 1])
        records.append(
            {
                "kind": kind,
                "line": line_no,
                "section": section,
                "text": excerpt,
                "grade": "editorial_excerpt",
                "line_links": [u.rstrip(".,;") for u in refs if len(u) <= 320][:2],
            }
        )
    return sorted(records, key=lambda r: r["line"])


def _source_matches(post: dict[str, Any], note: dict[str, Any]) -> bool:
    """Require an exact versioned arXiv ID or a matching proceedings identity."""
    url = note["url"]
    if "identity" in note:
        # A namesake may be mentioned in the same introduction. Require a manually
        # pinned DOI and versioned PDF on the same line of this exact review blob.
        identity = note["identity"]
        if post["arxiv"] or not post["doi"] or post["doi"] != identity["doi"]:
            return False
        if not re.fullmatch(r"https://arxiv\.org/pdf/\d{4}\.\d{4,5}v\d+#page=[1-9]\d*", url):
            return False
        sources = {
            s["url"].split("#")[0]
            for s in post["evidence"]["sources"]
            if s["line"] == identity["line"]
        }
        return {url.split("#")[0], "https://doi.org/" + post["doi"]} <= sources
    if re.fullmatch(r"https://arxiv\.org/(?:pdf|html)/\d{4}\.\d{4,5}v\d+(?:#page=[1-9]\d*)?", url):
        pid = ARXIV.search(url)[1]
        return post["arxiv"] in {pid, pid.split("v")[0]}
    acl = re.fullmatch(r"https://aclanthology\.org/([\w.-]+)\.pdf#page=[1-9]\d*", url)
    if acl:
        return post["doi"] == "10.18653/v1/" + acl[1]
    conference = re.fullmatch(
        r"https://proceedings\.neurips\.cc/paper_files/paper/(\d{4})/file/([a-f0-9]{32})-Paper-Conference\.pdf#page=[1-9]\d*",
        url,
    )
    if not conference:
        return False
    expected = f"https://proceedings.neurips.cc/paper_files/paper/{conference[1]}/hash/{conference[2]}-Abstract-Conference.html"
    return any(
        s["url"] == expected and s["origin"] == "bibliography" for s in post["evidence"]["sources"]
    )


def _evidence(text: str, body: str, view: str, skips: Counter[str]) -> dict[str, Any]:
    lines = _lines(text)
    intro = [s for s in (lines[:20] + body.splitlines()[:15]) if HEAD.match(s)]
    # Restrict identity to the bibliographic block. Other references are leads only.
    block = "\n".join(intro) if intro else text[:600]
    ids = set(ARXIV.findall(block))
    bases = {v.split("v")[0] for v in ids}
    versions = {v for v in ids if "v" in v}
    ref = next(iter(versions or bases)) if len(bases) == 1 and len(versions) <= 1 else None
    # Repeated explicitly attributed figure captions in a single-paper review can
    # supply the edition when the introductory bibliography is absent.
    if not ids:
        captions = [
            m[1]
            for line in lines
            if line.startswith("*") and "출처" in line
            for m in ARXIV.finditer(line)
            if "v" in m[1]
        ]
        if len(captions) >= 2 and len(set(captions)) == 1:
            ref = captions[0]
    dois = {d.rstrip(".") for d in DOI.findall(block)}
    hints = {}
    anchors = []
    repositories = {}
    seen = set()
    for i, line in enumerate(lines, 1):
        if not line:
            continue
        for key, pattern in HINTS.items():
            if key not in hints and re.search(pattern, line, re.I):
                hints[key] = i
        for project in re.findall(r"https://github\.com/[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+", line):
            if len(repositories) < 5:
                repositories.setdefault(project.rstrip("."), i)
        urls = SOURCE.findall(line)
        for paper_id in ARXIV.findall(line):
            if not any(paper_id in url for url in urls):
                urls.append("https://arxiv.org/abs/" + paper_id)
        for url in urls:
            url = url.rstrip(".,;")
            key = url.split("#")[0]
            if key not in seen and len(url) <= 320:
                anchors.append(
                    {
                        "line": i,
                        "url": url,
                        "origin": "bibliography" if HEAD.match(line) else "mentioned",
                    }
                )
                seen.add(key)
    anchors.sort(
        key=lambda r: (r["origin"] != "bibliography", not (ref and ref in r["url"]), r["line"])
    )
    planning = next((i for i, line in enumerate(lines, 1) if PLANNING.search(line)), None)
    return {
        **({"warning": {"kind": "planning_values", "line": planning}} if planning else {}),
        "terms": _terms(lines),
        "view": view,
        "sources": anchors[:8],
        "repositories": repositories,
        "source_count": len(seen),
        "condition_lines": hints,
        "arxiv": ref,
        "doi": next(iter(dois)) if len(dois) == 1 else None,
        "skips": dict(skips),
        "outcome": "pending",
    }


def attach_checks(posts: dict[str, Any], notes: list[dict[str, Any]]) -> list[str]:
    """A check is valid only for the same review file, coordinates and exact cell strings."""
    stale = set()
    used = set()
    annotated = set()
    for note in notes:
        slug = note["slug"]
        post = posts.get(slug)
        if not post or post["blob"] != note["blob"]:
            stale.add(slug)
            continue
        table = next((t for t in post["tables"] if t["line"] == note["line"]), None)
        tag = f"{slug}:{note['line']}"
        if (
            not table
            or tag in annotated
            or not note["groups"]
            or post["evidence"].get("warning")
            or not _source_matches(post, note)
        ):
            raise ValueError(f"Missing table or conflicting paper version for {tag}")
        annotated.add(tag)
        lookup = {r[0]: dict(zip(table["header"][1:], r[1:], strict=True)) for r in table["rows"]}
        exclusions = note.get("exclusions", {})
        for axis, reasons in exclusions.items():
            labels = lookup if axis == "row" else table["header"][1:]
            if (
                axis not in ("row", "column")
                or not reasons
                or any(key not in labels or not reason.strip() for key, reason in reasons.items())
            ):
                raise ValueError(f"Invalid excluded coordinate for {tag}")
        if exclusions:
            table["exclusions"] = exclusions
            table["exclusion_source"] = note["url"]
        for group in note["groups"]:
            keys = group.keys() & {"row", "column"}
            conditions = group["conditions"]
            if (
                len(keys) != 1
                or set(conditions) != CONTROL_KEYS
                or not all(isinstance(v, str) and v.strip() for v in conditions.values())
                or not all(group[k].strip() for k in ("original_table", "caveat"))
                or len(group["values"]) < 2
            ):
                raise ValueError(f"Invalid evidence group for {tag}")
            statistic = group.get("statistic")
            if statistic is not None and (
                not isinstance(statistic, dict)
                or statistic.get("center") != "mean"
                or statistic.get("spread") != "sd"
                or type(statistic.get("runs")) is not int
                or statistic["runs"] < 2
                or set(statistic) != {"center", "spread", "runs"}
            ):
                raise ValueError(f"Invalid statistic for {tag}")
            components = group.get("components")
            metric_keys = {"metric", "unit", "direction"}
            if components is not None and (
                not isinstance(components, list)
                or len(components) != 2
                or statistic
                or bool(metric_keys & group.keys())
                or any(not isinstance(c, dict) or set(c) != metric_keys for c in components)
                or len({c["metric"].strip().casefold() for c in components}) != 2
            ):
                raise ValueError(f"Invalid metric components for {tag}")
            for spec in components or [group]:
                if (
                    not spec["metric"].strip()
                    or spec["direction"] not in ("higher", "lower")
                    or spec["unit"]
                    not in ("%", "score", "s", "tokens", "steps", "months", "MB", "USD")
                ):
                    raise ValueError(f"Invalid measurement for {tag}")
            if table.get("addressing") == "source_line":
                if "column" not in group or set(group.get("row_labels", {})) != set(
                    group["values"]
                ):
                    raise ValueError(f"Each source line needs a checked row label for {tag}")
                anchors = group.get("continuation_sources", {})
                required = {
                    key: table["continuations"][key]
                    for key in group["values"]
                    if key in table["continuations"]
                }
                if anchors != required:
                    raise ValueError(f"Unconfirmed continuation for {tag}")
                first = table["header"][1]
                for key, labels in group["row_labels"].items():
                    if not labels or first not in labels or key not in lookup:
                        raise ValueError(f"Unresolved row label for {tag} {key}")
                    for field, value in labels.items():
                        origin = anchors.get(key, key) if field == first else key
                        if (
                            not value
                            or lookup.get(origin, {}).get(field) != value
                            or field == group["column"]
                        ):
                            raise ValueError(f"Unresolved row label for {tag} {key}")
            elif "continuation_sources" in group or "row_labels" in group:
                raise ValueError(f"Unexpected source-line metadata for {tag}")
            pattern = PAIRED if components else SPREAD if statistic else VALUE
            for label, expected in group["values"].items():
                row = group.get("row", label)
                col = group.get("column", label)
                coord = (tag, row, col)
                if (
                    coord in used
                    or row in exclusions.get("row", {})
                    or col in exclusions.get("column", {})
                    or lookup.get(row, {}).get(col) != expected
                    or not pattern.fullmatch(expected)
                    or (expected.endswith("%") and group["unit"] != "%")
                    or (expected.endswith("달러") != (group.get("unit") == "USD"))
                    or ("(계산)" in col or col in ("차이", "Δ", "Change"))
                ):
                    raise ValueError(f"Unmatched or duplicate evidence {coord}")
                used.add(coord)
            check = {k: v for k, v in group.items() if k != "values"}
            if statistic:
                check["summaries"] = {}
                for label, raw in group["values"].items():
                    center, spread = SPREAD.fullmatch(raw).groups()
                    check["summaries"][label] = {
                        "mean": center.replace(",", "").replace("−", "-"),
                        "dispersion": spread.replace(",", ""),
                    }
            check.update(members=list(group["values"]), url=note["url"])
            if components:
                check.pop("components")
                for pos, component in enumerate(components):
                    table.setdefault("checks", []).append(
                        {
                            **check,
                            **component,
                            "component": component["metric"],
                            "component_index": pos,
                            "component_order": [c["metric"] for c in components],
                        }
                    )
            else:
                table.setdefault("checks", []).append(check)
            table["grade"] = "source_checked_subset"
    return sorted(stale)


def review_step(post: dict[str, Any]) -> str:
    """Route an unchecked review to its first unresolved task, without conferring a grade."""
    if post["evidence"].get("warning"):
        return "verify_measurement"
    if not (post["arxiv"] or post["doi"]):
        return "identify_paper"
    if not post["arxiv"] or "v" not in post["arxiv"]:
        return "confirm_edition"
    if any(
        t.get("url", "").startswith(f"https://arxiv.org/pdf/{post['arxiv']}#page=")
        for t in post["tables"]
    ):
        return "check_cited_page"
    if any(t.get("nearby_references") for t in post["tables"]):
        return "locate_reference"
    return "find_original_table"


def build(repo: Path, rev: str, *, notes_path: Path | None = None) -> dict[str, Any]:
    def git(*args: str) -> bytes:
        return subprocess.check_output(["git", "-C", str(repo), *args])  # noqa: S603, S607

    commit = git("rev-parse", "--verify", "--end-of-options", rev + "^{commit}").decode().strip()
    blobs = {
        line.split("\t", 1)[1]: line.split()[2]
        for line in git("ls-tree", "-r", commit, "posts").decode().splitlines()
    }
    files = {}
    with tarfile.open(fileobj=io.BytesIO(git("archive", commit, "posts"))) as archive:
        for item in archive:
            if item.isfile() and item.name.endswith(".md"):
                f = archive.extractfile(item)
                if f:
                    files[item.name] = f.read().decode()
    posts = {}
    for name, doc in sorted(files.items()):
        if name.endswith(".deep.md"):
            continue
        _, head, body = doc.split("---", 2)
        meta = {
            k: json.loads(v)
            for line in head.splitlines()
            if ": " in line
            for k, v in [line.split(": ", 1)]
            if k in {"published", "category", "title", "slug", "tags", "excerpt"}
        }
        if meta.get("published") is not True or meta.get("category") != "paper-review":
            continue
        slug = meta["slug"]
        if slug in posts or not re.fullmatch(r"[a-zA-Z0-9_-]+", slug) or name != f"posts/{slug}.md":
            raise ValueError(slug)
        deep = name[:-3] + ".deep.md"
        primary = deep if files.get(deep, "").strip() else name
        text = files[primary]
        skips: Counter[str] = Counter()
        found = tables(text, skips)
        facts = _evidence(text, body, "deep" if primary == deep else "easy", skips)
        posts[slug] = {
            "title": meta["title"],
            "tags": meta["tags"],
            "summary": meta["excerpt"][:250],
            "arxiv": facts.pop("arxiv"),
            "doi": facts.pop("doi"),
            "blob": blobs[primary],
            "evidence": facts,
            "passages": passages(text, include_text=bool(facts["sources"])),
            "links": sorted(set(re.findall(r"/blog/([a-zA-Z0-9_-]+)", body + text))),
            "tables": found,
        }
    notes = json.loads(
        (notes_path or Path(__file__).with_name("review_conditions.json")).read_text(
            encoding="utf-8"
        )
    )
    stale = attach_checks(posts, notes)
    for slug, post in posts.items():
        post["links"] = [s for s in post["links"] if s in posts and slug != s]
        checked = [t for t in post["tables"] if "checks" in t]
        post["evidence"]["checked_versions"] = sorted(
            {m[1] for t in checked for g in t["checks"] if (m := ARXIV.search(g["url"]))}
        )
        post["evidence"]["outcome"] = (
            "checked_subset"
            if checked
            else "needs_source_review"
            if post["tables"]
            else "no_addressable_table"
        )
        if post["evidence"]["outcome"] == "needs_source_review":
            post["evidence"]["review_step"] = review_step(post)
    return {"revision": commit, "stale_checks": stale, "posts": posts}


def coverage(data: dict[str, Any]) -> dict[str, Any]:
    entries = list(data["posts"].values())
    ts = [t for p in entries for t in p["tables"]]
    groups = [g for t in ts for g in t.get("checks", [])]
    return {
        "revision": data["revision"],
        "reviews": len(entries),
        "outcomes": dict(Counter(p["evidence"]["outcome"] for p in entries)),
        "review_steps": dict(
            Counter(p["evidence"]["review_step"] for p in entries if "review_step" in p["evidence"])
        ),
        "with_source_links": sum(bool(p["evidence"]["sources"]) for p in entries),
        "with_condition_hints": sum(
            bool(set(p["evidence"]["condition_lines"]) & CONTROL_KEYS) for p in entries
        ),
        "with_repository_links": sum(bool(p["evidence"]["repositories"]) for p in entries),
        "with_structured_terms": sum(bool(p["evidence"]["terms"]) for p in entries),
        "tables": len(ts),
        "rows": sum(len(t["rows"]) for t in ts),
        "skipped": dict(sum((Counter(p["evidence"]["skips"]) for p in entries), Counter())),
        "source_line_tables": sum(t.get("addressing") == "source_line" for t in ts),
        "tables_with_uncertainty": sum("uncertainty" in t["value_kinds"] for t in ts),
        "tables_with_footnotes": sum("footnote" in t["value_kinds"] for t in ts),
        "measurement_warnings": sum("warning" in p["evidence"] for p in entries),
        "checked_tables": sum("checks" in t for t in ts),
        "comparison_groups": len(groups),
        "checked_cells": sum(len(g["members"]) for g in groups if not g.get("component_index")),
        "checked_measurements": sum(len(g["members"]) for g in groups),
        "paired_tables": sum("paired" in t["value_kinds"] for t in ts),
        "reviews_with_passages": sum(bool(p["passages"]) for p in entries),
        "passages": sum(len(p["passages"]) for p in entries),
        "distinct_pairs": sum(comb(len(g["members"]), 2) for g in groups),
        "stale_checks": data["stale_checks"],
    }


def render(data: dict[str, Any]) -> str:
    lines = [
        json.dumps(k) + ":" + json.dumps(v, ensure_ascii=False, separators=(",", ":"))
        for k, v in data["posts"].items()
    ]
    prefix = json.dumps({k: v for k, v in data.items() if k != "posts"}, separators=(",", ":"))
    return prefix[:-1] + ',"posts":{\n' + ",\n".join(lines) + "\n}}\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("--rev", default=PIN)
    parser.add_argument("--check", action="store_true")
    parser.add_argument(
        "--audit", type=Path, help="Write a per-review source and follow-up ledger as JSON."
    )
    args = parser.parse_args()
    data = build(args.repo, args.rev)
    report = coverage(data)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.audit:
        if args.audit.resolve() == DEST.resolve():
            raise SystemExit("The audit and the package index must have different paths.")
        audit = {
            slug: {
                **p["evidence"],
                "title": p["title"],
                "passages": p["passages"],
                "url": "https://jiphyeonjeon.kr/blog/"
                + slug
                + ("?view=deep" if p["evidence"]["view"] == "deep" else ""),
                "blob": p["blob"],
                "arxiv": p["arxiv"],
                "doi": p["doi"],
                "tables": [
                    {
                        k: t[k]
                        for k in (
                            "line",
                            "end_line",
                            "value_kinds",
                            "addressing",
                            "continuations",
                            "header",
                            "grade",
                            "checks",
                            "exclusions",
                            "exclusion_source",
                            "nearby_references",
                            "rows",
                            "url",
                            "citation",
                            "citation_line",
                        )
                        if k in t
                    }
                    for t in p["tables"]
                ],
            }
            for slug, p in data["posts"].items()
        }
        args.audit.write_text(
            json.dumps({"coverage": report, "reviews": audit}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    if data["stale_checks"]:
        raise SystemExit(
            "Source reviews changed. Recheck or retire their annotations before rebuilding."
        )
    rendered = render(data)
    if args.check:
        if DEST.read_text(encoding="utf-8") != rendered:
            raise SystemExit("Index differs from the selected revision")
    else:
        DEST.write_text(rendered, encoding="utf-8")
