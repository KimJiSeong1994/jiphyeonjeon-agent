"""Published review metadata. Editorial relationships are not replication claims."""

import json
import re
from functools import cache
from importlib.resources import files
from typing import Any


@cache
def _index() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(
        files("jiphyeonjeon_mcp").joinpath("review_index.json").read_text(encoding="utf-8")
    )
    return data


def _tags(post: dict[str, Any]) -> set[str]:
    return {tag.casefold() for tag in post["tags"]} - {"paper-review", "paperreview"}


def _related(slug: str, posts: dict[str, Any]) -> list[dict[str, Any]]:
    post = posts[slug]
    tags = _tags(post)
    links = []
    for key, other in posts.items():
        if key == slug:
            continue
        shared = sorted(tags & _tags(other))
        if key in post["links"]:
            relation = "links_to"
        elif slug in other["links"]:
            relation = "linked_from"
        elif shared:
            relation = "shared_tags"
        else:
            continue
        links.append({"slug": key, "relation": relation, "tags": shared})
    return sorted(
        links, key=lambda r: (r["relation"] == "shared_tags", -len(r["tags"]), r["slug"])
    )[:6]


def _table_card(table: dict[str, Any]) -> dict[str, Any]:
    checks = table.get("checks", [])
    return {
        **{
            k: table[k]
            for k in ("line", "end_line", "header", "grade", "url", "citation", "nearby_references")
            if k in table
        },
        "addressing": table.get("addressing", "row_label"),
        "value_kinds": table["value_kinds"],
        "checked_cells": sum(len(g["members"]) for g in checks if not g.get("component_index")),
        "checked_measurements": sum(len(g["members"]) for g in checks),
        "components": sorted({g["component"] for g in checks if g.get("component")}),
        "datasets": sorted({g["conditions"]["dataset"] for g in checks}),
        "metrics": sorted({g["metric"] for g in checks}),
    }


def _review_url(slug: str, post: dict[str, Any]) -> str:
    return f"https://jiphyeonjeon.kr/blog/{slug}" + (
        "?view=deep" if post["evidence"]["view"] == "deep" else ""
    )


def search_knowledge(
    query: str,
    limit: int,
    *,
    evidence_only: bool = False,
    offset: int = 0,
    outcome: str | None = None,
    review_step: str | None = None,
    table_kind: str | None = None,
    passage_kind: str | None = None,
) -> dict[str, Any]:
    index = _index()
    posts = index["posts"]
    q = query.strip().casefold()
    terms = set(re.findall(r"[\w.-]+(?:@\d+k?)?", q))
    # A query for R@1 must not match R@10, even in a caption or a passage.
    cutoff = (
        re.compile(rf"(?<!\w){re.escape(q)}(?!\w)", re.ASCII)
        if re.fullmatch(r"[\w.-]+@\d+k?", q)
        else None
    )

    def contains(word: str, text: str) -> bool:
        return bool(cutoff.search(text)) if cutoff else word in text

    paper = re.search(r"\b\d{4}\.\d{4,5}(?:v\d+)?\b", q)
    doi = re.search(r"\b10\.\d{4,9}/[\w./-]+", q)
    if evidence_only and outcome not in (None, "checked_subset"):
        raise ValueError("대조 완료 표 필터와 선택한 검토 상태가 충돌합니다.")
    if review_step and (evidence_only or outcome not in (None, "needs_source_review")):
        raise ValueError("후속 작업은 원문 대조 전인 리뷰에서만 조회할 수 있습니다.")
    if passage_kind and (evidence_only or table_kind):
        raise ValueError("해설 자료와 실험표 조건은 따로 조회하세요.")
    hits = []
    selected: dict[str, list[dict[str, Any]]] = {}
    for slug, post in posts.items():
        checked = post["evidence"]["outcome"] == "checked_subset"
        if outcome and post["evidence"]["outcome"] != outcome:
            continue
        if review_step and post["evidence"].get("review_step") != review_step:
            continue
        searched = (
            []
            if passage_kind
            else [
                t
                for t in post["tables"]
                if (not evidence_only or t.get("checks"))
                and (
                    not (cutoff and evidence_only)
                    or any(cutoff.search(g["metric"].casefold()) for g in t["checks"])
                )
                and (
                    not table_kind
                    or table_kind in t["value_kinds"]
                    or (table_kind == "grouped" and t.get("addressing") == "source_line")
                )
            ]
        )
        if not searched and (table_kind or evidence_only):
            continue
        excerpts = [
            item for item in post["passages"] if passage_kind in (None, "all", item["kind"])
        ]
        if passage_kind and not excerpts:
            continue
        tags = _tags(post)
        title = post["title"].casefold()
        if q == slug or q == title:
            score = 10000
        elif q == "*":
            score = 1
        elif doi:
            score = int(doi[0] == (post["doi"] or "").casefold())
        elif paper:
            ref = (post["arxiv"] or "").casefold()
            refs = {ref, *post["evidence"]["checked_versions"]}
            score = int(paper[0] in refs or any(paper[0] == v.split("v")[0] for v in refs))
        elif passage_kind:
            # Table headings and unrelated paragraphs cannot satisfy a passage search.
            text = " ".join(f"{p['section']} {p['text']}" for p in excerpts).casefold()
            score = sum(
                4
                if contains(word, text)
                else 2
                if word in tags or contains(word, title) or word in slug
                else 0
                for word in terms
            )
        else:
            facts = " ".join(
                " ".join([g["metric"], *g["conditions"].values()])
                for table in searched
                for g in table.get("checks", [])
            ).casefold()
            headers = (
                ""
                if evidence_only
                else " ".join(" ".join(t["header"]) for t in searched).casefold()
            )
            candidates = (
                {
                    value.casefold()
                    for group in post["evidence"]["terms"].values()
                    for value in group
                }
                if not evidence_only
                else set()
            )
            text = " ".join(p["text"] for p in excerpts).casefold() if not post["tables"] else ""
            score = sum(
                6
                if contains(word, facts)
                else 4
                if word in tags or word in candidates
                else 3
                if contains(word, title) or word in slug
                else 2
                if contains(word, headers)
                else 1
                if contains(word, post["summary"].casefold()) or contains(word, text)
                else 0
                for word in terms
            )
        if score:
            hits.append((-score, not checked, slug))
            selected[slug] = searched
    results = []
    for _, _, slug in sorted(hits)[offset : offset + limit]:
        post = posts[slug]
        evidence = post["evidence"]
        cards = [_table_card(t) for t in selected[slug]]
        cards.sort(key=lambda c: -c["checked_cells"])
        results.append(
            {
                "slug": slug,
                "url": "https://jiphyeonjeon.kr/blog/" + slug,
                **{key: post[key] for key in ("arxiv", "doi", "title", "summary", "tags", "blob")},
                "related": _related(slug, posts),
                "evidence": {**evidence, "sources": evidence["sources"][:3]},
                "review_url": _review_url(slug, post),
                "tables": cards,
                "passage_kinds": [p["kind"] for p in post["passages"]],
                "passages": [
                    p
                    for p in post["passages"]
                    if passage_kind in ("all", p["kind"])
                    or (not passage_kind and not post["tables"])
                ],
            }
        )
    return {
        "revision": index["revision"],
        "indexed_reviews": len(posts),
        "checked_reviews": sum(
            p["evidence"]["outcome"] == "checked_subset" for p in posts.values()
        ),
        "matches": len(hits),
        "next_offset": offset + limit if offset + limit < len(hits) else None,
        "results": results,
        "source": "editorial_review",
    }


def review_table(slug: str, line: int, *, evidence_only: bool = False) -> dict[str, Any]:
    index = _index()
    post = index["posts"].get(slug)
    if post:
        for table in post["tables"]:
            if table["line"] == line and (not evidence_only or table.get("checks")):
                return {
                    "slug": slug,
                    "revision": index["revision"],
                    "blob": post["blob"],
                    "source": "editorial_review",
                    "view": post["evidence"]["view"],
                    "warning": post["evidence"].get("warning"),
                    "review_url": _review_url(slug, post),
                    **table,
                }
    raise ValueError("해당 판본의 표 번호와 원문 대조 범위를 확인해 주세요.")


def editorial_cell(
    slug: str, line: int, row: str, column: str, component: str | None = None
) -> dict[str, Any]:
    table = review_table(slug, line)
    header = table["header"]
    found = next((r for r in table["rows"] if r[0] == row), None)
    if found is None or column not in header[1:]:
        raise ValueError("색인 표의 행과 열 이름을 그대로 사용하세요.")
    source = {k: table[k] for k in ("slug", "revision", "blob", "line", "view", "review_url")}
    source.update(
        row=row,
        column=column,
        value=found[header.index(column)],
        basis="editorial_transcription",
        grade="editorial_only",
    )
    if table.get("warning"):
        source["warning"] = table["warning"]
    exclusions = table.get("exclusions", {})
    reasons = [
        exclusions[axis][key]
        for axis, key in (("row", row), ("column", column))
        if key in exclusions.get(axis, {})
    ]
    if reasons:
        source["warning"] = {
            "kind": "excluded_measurement",
            "reasons": reasons,
            "url": table["exclusion_source"],
        }
    if table.get("addressing") == "source_line":
        source["addressing"] = "source_line"
        source["original_label"] = found[1]
        if row in table["continuations"]:
            source["continuation_of"] = table["continuations"][row]
    for i, g in enumerate(table.get("checks", [])):
        # Only the explicitly listed intersection receives the conditions.
        if g.get("row") == row and column in g["members"]:
            method = column
        elif g.get("column") == column and row in g["members"]:
            method = row
        else:
            continue
        if "component" in g:
            source["available_components"] = g["component_order"]
            if component != g["component"]:
                continue
            parts = source["value"].split("/")
            pos = g["component_index"]
            if len(parts) != 2 or pos not in (0, 1) or g["component_order"][pos] != component:
                raise ValueError("해당 셀의 지표 순서가 대조 기록과 일치하지 않습니다.")
            source["component"] = component
            source["selected_value"] = parts[pos].strip()
        source.update(
            {
                k: g[k]
                for k in (
                    "conditions",
                    "direction",
                    "metric",
                    "unit",
                    "original_table",
                    "url",
                    "caveat",
                )
            },
            method=method,
            grade="source_checked",
            group=f"{slug}:{line}:{i}",
        )
        if "row_labels" in g:
            source["row_labels"] = g["row_labels"][method]
            source["method_label"] = " · ".join(source["row_labels"].values())
        if "statistic" in g:
            source["statistic"] = g["statistic"]
            source.update(g["summaries"][method])
        break
    if component and source.get("component") != component:
        raise ValueError("해당 좌표에서 원문 대조가 끝난 지표명을 지정하세요.")
    return source
