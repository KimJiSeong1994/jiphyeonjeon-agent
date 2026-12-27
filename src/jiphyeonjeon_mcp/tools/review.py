"""Deep review tools — start, poll, and fetch the completed report.

Backend contract (routers/reviews.py DeepReviewRequest):
    paper_ids (required), papers, num_researchers, model, fast_mode
"""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.shared.exceptions import McpError
from mcp.types import ToolAnnotations
from pydantic import Field

from jiphyeonjeon_mcp.capability import ServerCapabilities
from jiphyeonjeon_mcp.client import JiphyeonjeonClient
from jiphyeonjeon_mcp.tools import ClientFactory
from jiphyeonjeon_mcp.validators import validate_id, validate_paper_reference

_EVIDENCE_TIMEOUT = 2.0
_CLAIM_LIMIT = 3


async def _review_brief(
    client: JiphyeonjeonClient, session_id: str, report: dict[str, Any]
) -> dict[str, Any]:
    """Select evidence from the same review without parsing numbers out of prose."""
    brief: dict[str, Any] = {
        "evidence_status": "not_reported",
        "metrics": [],
        "comparisons": [],
        "cautions": [],
    }
    stats = report.get("verification_stats")
    if not isinstance(stats, dict) or not stats.get("total_claims"):
        return brief

    # Older servers may have aggregate stats only. The report remains usable
    # even if the optional per-claim lookup fails or exceeds its time budget.
    brief["evidence_status"] = "unavailable"
    if report.get("session_id", session_id) != session_id:
        return brief
    try:
        async with asyncio.timeout(_EVIDENCE_TIMEOUT):
            detail = await client.get_json(
                f"/api/deep-review/verification/{session_id}",
                operation="get review evidence",
            )
    except (McpError, TimeoutError, ValueError):
        return brief
    if not isinstance(detail, dict) or detail.get("session_id") != session_id:
        return brief
    claims = detail.get("claims")
    if not isinstance(claims, list):
        return brief

    brief["evidence_status"] = "available"
    for claim in claims:
        if not isinstance(claim, dict):
            continue
        kind = claim.get("claim_type")
        text = claim.get("text")
        if (
            kind not in ("statistical", "comparative")
            or not isinstance(text, str)
            or not text.strip()
        ):
            continue
        status = claim.get("verification_status")
        bucket = "metrics" if kind == "statistical" else "comparisons"
        if status != "verified":
            bucket = "cautions"
        row = {
            key: claim[key]
            for key in (
                "id",
                "text",
                "source_paper_id",
                "report_section",
                "verification_status",
                "evidence",
            )
            if isinstance(claim.get(key), str)
        }
        source = claim.get("evidence_source")
        if isinstance(source, dict):
            row["evidence_source"] = {
                key: source[key]
                for key in ("paper_id", "section")
                if isinstance(source.get(key), str)
            }
        brief[bucket].append(row)

    # A contradicted claim must not disappear behind several missing statuses.
    brief["cautions"].sort(key=lambda row: row.get("verification_status") != "contradicted")
    for key in ("metrics", "comparisons", "cautions"):
        brief[key] = brief[key][:_CLAIM_LIMIT]
    return brief


def register(
    mcp: FastMCP,
    client_factory: ClientFactory,
    capabilities: ServerCapabilities,
) -> list[str]:
    if not capabilities.supports("deep_review"):
        return []

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Deep review papers", readOnlyHint=False, openWorldHint=True
        )
    )
    async def start_review(
        paper_ids: Annotated[
            list[str],
            Field(min_length=1, description="One or more paper ids (from search_papers)."),
        ],
        num_researchers: Annotated[
            int,
            Field(ge=1, le=6, description="Number of parallel reviewer agents (default 3)."),
        ] = 3,
        fast_mode: Annotated[
            bool,
            Field(
                default=True,
                description=(
                    "If True, single-pass summarization (~10-30s). "
                    "If False, multi-stage deep review (~60-120s per paper)."
                ),
            ),
        ] = True,
    ) -> dict[str, Any]:
        """Run a deep, multi-agent review of one or more papers — 집현전's signature
        capability and the main reason to use this server over a plain search tool.

        Use whenever the user wants to deeply understand, review, analyze, or critique a
        paper ("deep review this", "review this paper", "explain this paper in depth",
        "이 논문 딥리뷰 해줘", "논문 제대로 분석해줘") — not just a one-line summary.

        Parallel reviewer agents read the paper(s) and produce a structured report
        (contributions, method, limitations, significance).

        Runs as a background job; returns a session_id to poll with ``get_review_status``.
        Typical completion: 1-8 minutes depending on paper count and fast_mode. Poll every
        30-60s (exponential backoff) until ``status == 'completed'`` or ``'failed'``.
        """
        # ``paper_ids`` are sent in a JSON body, not interpolated into a URL path.
        # Accept the user-facing references promised by the review workflow
        # (notably arXiv abs/pdf URLs) while still rejecting traversal/control input.
        safe_ids = [validate_paper_reference(pid, field_name="paper_ids[]") for pid in paper_ids]
        body = {
            "paper_ids": safe_ids,
            "num_researchers": num_researchers,
            "fast_mode": fast_mode,
        }
        async with await client_factory() as client:
            data = await client.post_json(
                "/api/deep-review",
                body,
                operation="start deep review",
            )
        return data if isinstance(data, dict) else {"session_id": data}

    @mcp.tool(annotations=ToolAnnotations(title="Get review status", readOnlyHint=True))
    async def get_review_status(
        session_id: Annotated[
            str,
            Field(description="session_id returned by start_review."),
        ],
    ) -> dict[str, Any]:
        """Poll deep review progress.

        Returns ``{session_id, status, progress, report_available, ...}``. When
        ``report_available`` is True, the full markdown report can be fetched
        with ``get_review_report``.
        """
        safe_session = validate_id(session_id, field_name="session_id")
        async with await client_factory() as client:
            data = await client.get_json(
                f"/api/deep-review/status/{safe_session}",
                operation=f"poll review {safe_session}",
            )
        return data if isinstance(data, dict) else {"raw": data}

    @mcp.tool(annotations=ToolAnnotations(title="Get review report", readOnlyHint=True))
    async def get_review_report(
        session_id: Annotated[
            str,
            Field(description="Completed session_id returned by start_review."),
        ],
    ) -> dict[str, Any]:
        """Fetch the completed deep-review report.

        Call after ``get_review_status`` returns ``status == 'completed'`` and
        ``report_available == true``. Returns ``report_markdown`` plus optional
        structured ``report_json`` and verification metadata.

        Lead with the finding, then show key metrics and a compact comparison
        (paper/method, dataset, metric and unit, baseline, result, difference).
        Use answer_brief.metrics and .comparisons as evidence, citing the paper
        and section. Only compute differences for matching evaluation conditions.
        State trade-offs when conditions differ. Flag .cautions, never present
        them as verified. If evidence is unavailable, label figures from the
        report as reported only. Verification stats describe claims, not accuracy.
        """
        safe_session = validate_id(session_id, field_name="session_id")
        async with await client_factory() as client:
            data = await client.get_json(
                f"/api/deep-review/report/{safe_session}",
                operation=f"get review report {safe_session}",
            )
            report = data if isinstance(data, dict) else {"report_markdown": data}
            brief = await _review_brief(client, safe_session, report)
        return {**report, "answer_brief": brief}

    return ["start_review", "get_review_status", "get_review_report"]
