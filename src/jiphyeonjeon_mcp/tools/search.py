"""search_papers tool — wraps POST /api/search.

Backend contract (routers/search.py SearchRequest):
    query, max_results, sources, sort_by, year_start, year_end, author,
    criteria, category, fast_mode, save_papers, collect_references, extract_texts
Response (SearchResponse): ``{results: {source: [papers]}, total, query_analysis, ...metadata}``.
We flatten ``results`` into a single deduplicated list while preserving source
grouping and response metadata.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import date
from statistics import median
from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from jiphyeonjeon_mcp.capability import ServerCapabilities
from jiphyeonjeon_mcp.tools import ClientFactory


def _paper_identities(paper: dict[str, Any]) -> set[str]:
    """Return stable cross-source identifiers used for deterministic deduplication."""
    identities: set[str] = set()
    for key in ("doc_id", "id", "arxiv_id", "doi"):
        value = paper.get(key)
        if isinstance(value, str) and value.strip():
            normalized = value.strip().lower()
            for prefix in ("arxiv:", "arxiv-", "doi:"):
                if normalized.startswith(prefix):
                    normalized = normalized.removeprefix(prefix)
            identities.add(normalized)
    if not identities:
        title = paper.get("title")
        year = paper.get("year")
        if isinstance(title, str) and title.strip():
            identities.add(f"title:{' '.join(title.lower().split())}|year:{year or ''}")
    return identities


def _publication_year(paper: dict[str, Any]) -> int | None:
    year = str(paper.get("year")).strip()
    if len(year) == 4 and year.isdecimal() and int(year) >= 1000:
        return int(year)
    # arXiv search results can supply an ISO date instead of a year.
    published = paper.get("published_date")
    if isinstance(published, str):
        try:
            return date.fromisoformat(published).year
        except ValueError:
            pass
    return None


def _citation_count(paper: dict[str, Any], source: str) -> int | None:
    value = str(paper.get("citations")).strip()
    if not value.isdecimal() or len(value) > 15:
        return None
    count = int(value)
    # The DBLP adapter supplies a placeholder zero. arXiv does not report counts.
    if count == 0 and source.casefold() in {"dblp", "arxiv"}:
        return None
    return count


def _search_brief(papers: list[dict[str, Any]]) -> dict[str, Any]:
    """Keep the rows aligned with papers without repeating titles or abstracts."""
    rows: list[dict[str, Any]] = []
    years: list[int] = []
    cohorts: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for index, paper in enumerate(papers):
        name = paper.get("source")
        source = name.strip() if isinstance(name, str) else ""
        year = _publication_year(paper)
        citations = _citation_count(paper, source)
        row = {
            "paper_index": index,
            "source": source or None,
            "year": year,
            "citations": citations,
        }
        rows.append(row)
        if year is not None:
            years.append(year)
            if source and citations is not None:
                cohorts[source.casefold(), year].append(row)

    for cohort in cohorts.values():
        if len(cohort) < 3:
            continue
        baseline = median(row["citations"] for row in cohort)
        for item in cohort:
            item["comparison"] = {
                "sample_size": len(cohort),
                "median": baseline,
                "difference": item["citations"] - baseline,
            }

    return {
        "paper_count": len(papers),
        "years_known": len(years),
        "year_range": [min(years), max(years)] if years else None,
        "citations_known": sum(row["citations"] is not None for row in rows),
        "rows": rows,
    }


def _global_rank(paper: dict[str, Any]) -> float:
    rank = paper.get("_rank")
    return rank if type(rank) is int and rank >= 0 else float("inf")


def _search_result(data: Any) -> dict[str, Any]:
    """Normalize grouped and flat responses before computing any indicators."""
    result = dict(data) if isinstance(data, dict) else {}
    raw = data if isinstance(data, list) else result.pop("results", result.get("papers"))
    groups: Iterable[tuple[str | None, Any]]
    if isinstance(raw, dict):
        result["by_source"] = raw
        groups = raw.items()
    else:
        groups = [(None, raw)]

    candidates: list[dict[str, Any]] = []
    for source, papers in groups:
        if not isinstance(papers, list):
            raise ValueError("집현전 검색 결과에서 논문 목록을 읽을 수 없습니다.")
        for paper in papers:
            if not isinstance(paper, dict):
                raise ValueError("집현전 검색 결과에 잘못된 논문 데이터가 있습니다.")
            item = dict(paper)
            if source is not None:
                item.setdefault("source", source)
            candidates.append(item)

    # Reconstruct the backend's cross-source order before choosing a duplicate.
    # Stable sorting preserves input order on older responses without _rank.
    flat: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in sorted(candidates, key=_global_rank):
        identities = _paper_identities(item)
        duplicate = bool(identities & seen)
        seen.update(identities)
        if not duplicate:
            flat.append(item)

    if "total" in result and result["total"] != len(flat):
        result["source_total"] = result["total"]
    result.update(papers=flat, total=len(flat), answer_brief=_search_brief(flat))
    return result


def register(
    mcp: FastMCP,
    client_factory: ClientFactory,
    capabilities: ServerCapabilities,
) -> list[str]:
    if not capabilities.supports("search"):
        return []

    @mcp.tool(
        annotations=ToolAnnotations(title="Search papers", readOnlyHint=True, openWorldHint=True)
    )
    async def search_papers(
        query: Annotated[
            str,
            Field(min_length=1, description="Natural-language query (Korean or English)."),
        ],
        max_results: Annotated[
            int,
            Field(ge=1, le=50, description="Max number of results (default 10, cap 50)."),
        ] = 10,
        sources: Annotated[
            list[str] | None,
            Field(
                default=None,
                description=(
                    "Optional paper sources to query. Allowed: arxiv, connected_papers, "
                    "google_scholar, openalex, dblp, openalex_korean. "
                    "Defaults to backend behavior."
                ),
            ),
        ] = None,
        year_start: Annotated[
            int | None,
            Field(default=None, description="Earliest publication year (inclusive)."),
        ] = None,
        year_end: Annotated[
            int | None,
            Field(default=None, description="Latest publication year (inclusive)."),
        ] = None,
        author: Annotated[
            str | None,
            Field(
                default=None,
                description=(
                    "Keep only papers by this author. Use the surname only; a full "
                    "name misses papers that list a middle initial. Put the topic in "
                    "query, not the name."
                ),
            ),
        ] = None,
        sort_by: Annotated[
            Literal["relevance", "submittedDate", "lastUpdatedDate"] | None,
            Field(
                default=None,
                description=(
                    "Result order. Omit for relevance. Either date order lists newest "
                    "first, skips relevance ranking and ignores criteria."
                ),
            ),
        ] = None,
        criteria: Annotated[
            list[Annotated[str, Field(min_length=1, max_length=120, pattern=r"\S")]] | None,
            Field(
                default=None,
                max_length=8,
                description=(
                    "Conditions a relevant paper must meet, one short English phrase "
                    "each (task, method, dataset, metric, claim). They reorder the "
                    "fetched candidates and never filter them."
                ),
            ),
        ] = None,
        fast_mode: Annotated[
            bool,
            Field(
                default=True,
                description=(
                    "If True, skip heavy reranking/save paths for faster response. "
                    "Set False when you want save_papers and reference collection."
                ),
            ),
        ] = True,
    ) -> dict[str, Any]:
        """Find academic papers on a topic — searches arXiv, Google Scholar, OpenAlex,
        DBLP, Connected Papers, and OpenAlex Korean in one call via 집현전's hybrid
        retrieval + reranking.

        Use whenever the user wants to find, look up, discover, or search for papers
        ("find papers on X", "search arXiv for Y", "관련 논문 찾아줘").

        Say what the user wants through the arguments, not one long sentence:
        - A specific paper, named or clearly described: pass its arXiv ID, DOI, or
          exact title in straight double quotes as ``query``. These look the paper up directly
          instead of searching a topic. If nothing comes back, search the topic
          instead, because a remembered title can be wrong.
        - Papers by a person: surname in ``author``, topic only in ``query``. If
          nothing comes back, drop ``author`` and put the name in ``query``.
        - Recent work: set ``year_start`` and leave words like "latest" or "최신" out of
          ``query``. They switch the backend to date order, which ignores relevance.
          Use ``sort_by="submittedDate"`` only for strictly newest first.
        - A topic with conditions: a few English keywords for the topic in ``query``
          and each condition in ``criteria``.
        Write ``query`` in English keywords even when the user writes Korean, because
        the sources index English text. Keep Korean only when the user wants
        Korean-language papers (source ``openalex_korean``).

        Ranking is not a relevance verdict. Check every returned paper against each
        of the user's conditions using its title and abstract, present the ones that
        meet them, and name the condition a borderline paper misses. When fewer than
        three papers meet the conditions, search again with a reworded query (the
        method's proper name, a synonym, a broader or narrower term), at most three
        searches per request, then say what was not found instead of padding the list.
        ``criteria_applied`` false means ``criteria`` did not shape this order, for
        example under date sort, with no results, after a timeout or ranking failure,
        or on a backend older than the field.

        Returns ``{papers, total, by_source, ...metadata}`` where ``papers`` is a
        flattened and deduplicated list from all source-grouped buckets. Backend
        quality/diagnostic fields such as ``degraded``, ``query_hash``, and timing
        metadata are preserved. Pass a paper object directly to ``add_bookmark`` or
        a paper id to ``start_review``.

        For discovery and comparison answers, lead with the finding and use
        ``answer_brief`` for coverage, year range and a compact candidate table.
        Join each row to papers[paper_index] for title, venue and abstract evidence.
        Contrast methods and limitations when supported. A citation difference is
        relative to the median of this same-source, same-year sample (n >= 3).
        Show n and source. Null means unknown. Citations do not measure quality.
        Mention partial results when degraded or a source timed out.
        """
        body: dict[str, Any] = {
            "query": query,
            "max_results": max_results,
            "fast_mode": fast_mode,
            # In fast mode we also skip auto-save to keep latency low; user can
            # explicitly bookmark interesting papers afterwards.
            "save_papers": not fast_mode,
        }
        if sources:
            body["sources"] = sources
        if year_start is not None:
            body["year_start"] = year_start
        if year_end is not None:
            body["year_end"] = year_end
        if author:
            body["author"] = author
        # An explicit sort_by turns off the backend's own "latest" detection.
        if sort_by:
            body["sort_by"] = sort_by
        if criteria:
            body["criteria"] = criteria

        async with await client_factory() as client:
            data = await client.post_json(
                "/api/search",
                body,
                operation="search papers",
                # The full pipeline ran up to 41s in measurement; fast mode stayed under 20s.
                timeout=None if fast_mode else 120.0,
            )

        result = _search_result(data)
        if criteria:
            # Absent when ranking did not run, and on backends older than the field,
            # which accept criteria and silently drop them.
            interpretation = (result.get("metadata") or {}).get("interpretation") or {}
            result["criteria_applied"] = bool(interpretation.get("criteria"))
        return result

    return ["search_papers"]
