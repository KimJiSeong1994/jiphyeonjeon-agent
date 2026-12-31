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
            for k in ("line", "end_line", "header", "grade", "url", "citation")
            if k in table
        },
        "addressing": table.get("addressing", "row_label"),
        "value_kinds": table["value_kinds"],
        "checked_cells": sum(len(g["members"]) for g in checks),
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
    table_kind: str | None = None,
) -> dict[str, Any]:
    index = _index()
    posts = index["posts"]
    q = query.strip().casefold()
    terms = set(re.findall(r"[\w.-]+", q))
    paper = re.search(r"\b\d{4}\.\d{4,5}(?:v\d+)?\b", q)
    doi = re.search(r"\b10\.\d{4,9}/[\w./-]+", q)
    if evidence_only and outcome not in (None, "checked_subset"):
        raise ValueError("대조 완료 표 필터와 선택한 검토 상태가 충돌합니다.")
    hits = []
    selected: dict[str, list[dict[str, Any]]] = {}
    for slug, post in posts.items():
        checked = post["evidence"]["outcome"] == "checked_subset"
        if outcome and post["evidence"]["outcome"] != outcome:
            continue
        searched = [
            t
            for t in post["tables"]
            if (not evidence_only or t.get("checks"))
            and (
                not table_kind
                or table_kind in t["value_kinds"]
                or (table_kind == "grouped" and t.get("addressing") == "source_line")
            )
        ]
        if not searched and (table_kind or evidence_only):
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
            score = int(paper[0] in {ref, ref.split("v")[0], *post["evidence"]["checked_versions"]})
        else:
            facts = " ".join(
                " ".join([g["metric"], *g["conditions"].values()])
                for table in searched
                for g in table.get("checks", [])
            ).casefold()
            headers = " ".join(" ".join(t["header"]) for t in searched).casefold()
            candidates = (
                {
                    value.casefold()
                    for group in post["evidence"]["terms"].values()
                    for value in group
                }
                if not evidence_only
                else set()
            )
            score = sum(
                6
                if word in facts
                else 4
                if word in tags or word in candidates
                else 3
                if word in title or word in slug
                else 2
                if word in headers
                else 1
                if word in post["summary"].casefold()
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


def editorial_cell(slug: str, line: int, row: str, column: str) -> dict[str, Any]:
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
    return source
