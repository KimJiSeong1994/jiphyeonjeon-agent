"""Compare sourced observations. Never take numeric scores from tool arguments."""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator

from jiphyeonjeon_mcp.capability import ServerCapabilities
from jiphyeonjeon_mcp.knowledge import editorial_cell, review_table, search_knowledge
from jiphyeonjeon_mcp.measurements import CONTROLS, measurement, metric_direction, unknown
from jiphyeonjeon_mcp.tools import ClientFactory
from jiphyeonjeon_mcp.tools.review import review_evidence

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class Observation(BaseModel):
    """Reference one verified claim or one cell in a published review transcription."""

    model_config = ConfigDict(extra="forbid")
    session_id: Label | None = None
    claim_id: Label | None = None
    review_slug: Label | None = None
    review_blob: (
        Annotated[
            str,
            Field(
                pattern="^[0-9a-f]{40}$",
                description="For a saved citation, require this exact review file revision.",
            ),
        ]
        | None
    ) = None
    line: int | None = Field(default=None, ge=1)
    row: Label | None = None
    column: Label | None = None
    component: Label | None = Field(
        default=None, description="Exact named component of a reviewed paired cell, such as R@5."
    )
    dataset: Label | None = None
    split: Label | None = None
    model: Label | None = None
    budget: Label | None = None
    protocol: Label | None = Field(
        default=None, description="Other controls, hardware, training and metric definition."
    )
    unit: Label | None = Field(
        default=None,
        description="Use the source unit or 'score' for bare numbers in scenario mode.",
    )

    @model_validator(mode="after")
    def source_fields(self) -> Observation:
        private = (self.session_id, self.claim_id)
        public = (self.review_slug, self.line, self.row, self.column)
        if self.component and not self.review_slug:
            raise ValueError("component requires a public table coordinate.")
        if self.review_blob and not self.review_slug:
            raise ValueError("review_blob requires a public review.")
        if not ((all(private) and not any(public)) or (all(public) and not any(private))):
            raise ValueError("Provide session_id + claim_id, or review_slug + line + row + column.")
        return self


def _observed_cell(item: Observation, evidence: list[dict[str, Any]]) -> dict[str, Any]:
    if item.session_id:
        matches = [r for r in evidence if r.get("id") == item.claim_id]
        if len(matches) != 1:
            raise ValueError("리뷰에서 해당 주장을 하나로 식별할 수 없습니다.")
        claim = matches[0]
        source = claim.get("evidence_source") or {}
        grounded = (
            claim.get("verification_status") == "verified"
            and claim.get("verification_method") == "table_cell"
        )
        return {
            **source,
            "session_id": item.session_id,
            "claim_id": item.claim_id,
            "conflicts": [
                link["claim_id"]
                for link in claim.get("proposed_links", [])
                if link["relation"] == "contradicts"
            ],
            "basis": "verified_cell" if grounded else "unverified",
        }
    assert item.review_slug and item.line and item.row and item.column
    cell = editorial_cell(item.review_slug, item.line, item.row, item.column, item.component)
    if item.review_blob and cell["blob"] != item.review_blob:
        raise ValueError(
            "기존 판단과 다른 리뷰 판본입니다. 인용 위치와 실험 조건을 다시 확인하세요."
        )
    return cell


def _observation(
    item: Observation, evidence: list[dict[str, Any]], statistic: str | None = None
) -> dict[str, Any]:
    source = _observed_cell(item, evidence)
    metric = source.get("metric", source.get("column", ""))
    value, unit = measurement(source.get("selected_value", source.get("value", "")), metric)
    if statistic == "mean" and source.get("statistic", {}).get("center") == "mean":
        value = source["mean"]
    unit = unit or source.get("unit")
    if item.unit and not unknown(item.unit) and item.unit != (unit or "score"):
        raise ValueError("단위는 원문 셀·열 또는 검토된 판본에서 확인된 것만 쓸 수 있습니다.")
    declared = item.model_dump(include=set(CONTROLS))
    supplied = source.get("conditions", {})
    conflicts = []
    controls = {}
    assumed = []
    for key in CONTROLS:
        anchored = supplied.get(key)
        entered = declared[key]
        if not unknown(anchored):
            controls[key] = anchored
            if entered is not None and entered != anchored:
                conflicts.append(key)
        else:
            controls[key] = entered
            if not unknown(entered):
                assumed.append(key)
    result: dict[str, Any] = {
        "source": source,
        "selected_statistic": statistic,
        "declared_conditions": declared,
        "conditions": controls,
        "assumed": assumed,
        "conflicts_with_source": conflicts,
        "metric": metric,
        "unit": unit or item.unit,
        "unit_from_source": bool(unit),
        "unit_basis": "source" if unit else ("assumed" if item.unit == "score" else "unknown"),
        "expected_direction": source.get("direction") or metric_direction(metric),
    }
    if value is not None and source["basis"] != "unverified":
        result["value"] = value
    return result


def _coordinates(source: dict[str, Any]) -> tuple[Any, ...]:
    return tuple(
        source.get(k)
        for k in ("paper_id", "page", "table", "slug", "revision", "line", "row", "column")
    )


def _compare(a: dict[str, Any], b: dict[str, Any], mode: str) -> dict[str, Any]:
    missing = []
    mismatched = list(dict.fromkeys(a["conflicts_with_source"] + b["conflicts_with_source"]))
    for key in (*CONTROLS, "metric", "unit"):
        values = [r["conditions"].get(key, r.get(key)) for r in (a, b)]
        # Null is a real question category in MultiHop-RAG. Only free-form
        # controls and declared units interpret unknown-value placeholders.
        if (key == "metric" and not all(values)) or (
            key != "metric" and any(unknown(v) for v in values)
        ):
            missing.append(key)
        elif values[0] != values[1] and key not in mismatched:
            mismatched.append(key)
    for record in (a, b):
        source = record["source"]
        if (
            source.get("available_components")
            and not source.get("component")
            and "component" not in missing
        ):
            missing.append("component")
        if source.get("warning") and "measurement_status" not in missing:
            missing.append("measurement_status")
        if (
            source.get("addressing") == "source_line"
            and source["grade"] != "source_checked"
            and "row_review" not in missing
        ):
            missing.append("row_review")
        if (
            source.get("statistic", {}).get("center") != record["selected_statistic"]
            and "statistic" not in missing
        ):
            missing.append("statistic")
    if ("value" not in a or "value" not in b) and "statistic" not in missing:
        missing.append("evidence")
    if any(r["source"].get("conflicts") for r in (a, b)):
        missing.append("conflict_review")
    if not missing and not mismatched and mode == "evidence":
        if a["assumed"] or b["assumed"]:
            missing.append("source_conditions")
        if not a["unit_from_source"] or not b["unit_from_source"]:
            missing.append("source_unit")
    scales = [
        # A calibrated group may vary a teacher model while holding the student fixed.
        []
        if r["source"].get("group")
        else re.findall(r"(?<![\w.])\d+(?:\.\d+)?[BM](?!\w)", r["source"].get("row", "").upper())
        for r in (a, b)
    ]
    if all(scales) and scales[0] != scales[1] and "model" not in mismatched:
        mismatched.append("model")
    for row, scale in zip((a, b), scales, strict=True):
        declared = (row["conditions"].get("model") or "").upper()
        if (
            scale
            and re.search(r"\d[BM]\b", declared)
            and not all(
                re.search(r"(?<![\d.])" + re.escape(size) + r"\b", declared) for size in scale
            )
            and "model" not in mismatched
        ):
            mismatched.append("model")
    left, right = a["source"].get("group"), b["source"].get("group")
    if left and right and left != right:
        mismatched.append("comparison_group")
    if mode == "evidence" and any(r["source"].get("grade") == "editorial_only" for r in (a, b)):
        missing.append("source_check")
    if _coordinates(a["source"]) == _coordinates(b["source"]):
        mismatched.append("identical_reference")
    if missing or mismatched:
        return {"status": "not_comparable", "missing": missing, "mismatched": mismatched}
    return {
        "status": "scenario" if mode == "scenario" else "conditional",
        "difference": float(Decimal(b["value"]) - Decimal(a["value"])),
        "difference_unit": "%p" if a["unit"] == "%" else a["unit"],
        **(
            {"statistic": "mean", "significance": "not_assessed"} if a["selected_statistic"] else {}
        ),
    }


def _unique_group(cell: dict[str, Any]) -> dict[str, Any] | None:
    """Do not infer a method from a continued row, or choose between competing checks."""
    if cell.get("grade") != "source_checked" or cell.get("addressing") == "source_line":
        return None
    table = review_table(cell["slug"], cell["line"], evidence_only=True)
    row, column = cell["row"], cell["column"]
    if (
        table["blob"] != cell["blob"]
        or table["revision"] != cell["revision"]
        or table["header"][1:].count(column) != 1
        or sum(r[0] == row for r in table["rows"]) != 1
    ):
        return None
    matches: list[dict[str, Any]] = [
        group
        for group in table["checks"]
        if group.get("component") == cell.get("component")
        and (
            (group.get("row") == row and column in group["members"])
            or (group.get("column") == column and row in group["members"])
        )
    ]
    if len(matches) != 1 or matches[0]["members"].count(cell["method"]) != 1:
        return None
    return matches[0]


def _recover_baseline(
    original: Observation,
    baseline: dict[str, Any],
    candidate: dict[str, Any],
    verdict: dict[str, Any],
) -> dict[str, Any]:
    """Try the candidate's checked group once. Keep the initial hold and its controls intact."""

    def hold(reason: str) -> dict[str, Any]:
        return {"status": "not_comparable", "reason": reason}

    left, right = baseline["source"], candidate["source"]
    if original.review_blob:
        return hold("pinned_baseline")
    if (
        verdict["missing"]
        or "direction_warning" in verdict
        or "comparison_group" not in verdict["mismatched"]
        or set(verdict["mismatched"]) - {"comparison_group", "split", "model", "budget", "protocol"}
        or left["slug"] == right["slug"]
        or left["revision"] != right["revision"]
        or baseline["expected_direction"] != candidate["expected_direction"]
        or any(
            r["conflicts_with_source"]
            or r["assumed"]
            or r["selected_statistic"]
            or r["source"].get("component", r["metric"]) != r["metric"]
            for r in (baseline, candidate)
        )
    ):
        return hold("incompatible_evidence")

    group = _unique_group(right)
    if not group or not _unique_group(left):
        return hold("ambiguous_group")
    method = left["method"]
    if method == right["method"] or group["members"].count(method) != 1:
        return hold("no_unique_baseline")
    try:
        replacement = Observation(
            review_slug=right["slug"],
            review_blob=right["blob"],
            line=right["line"],
            row=group.get("row", method),
            column=group.get("column", method),
            component=right.get("component"),
            unit=original.unit,
            **baseline["declared_conditions"],
        )
        fresh = _observation(replacement, [])
    except ValueError:
        return hold("invalid_baseline")
    result = _compare(fresh, candidate, "evidence")
    if (
        result["status"] != "conditional"
        or fresh["source"].get("group") != right["group"]
        or fresh["source"].get("method") != method
        or not _unique_group(fresh["source"])
    ):
        return hold("baseline_not_comparable")
    return {
        **result,
        "baseline": fresh,
        "candidate_index": 1,
        "caveat": (
            "후보 논문의 같은 대조 그룹에서 기준선을 다시 읽은 별도 비교입니다. "
            "처음 지정한 두 셀의 비교는 보류합니다. 원논문의 보고값이며 재현 결과가 아닙니다."
        ),
    }


def register(
    mcp: FastMCP, client_factory: ClientFactory, capabilities: ServerCapabilities
) -> list[str]:
    if not capabilities.supports("deep_review"):
        return []
    return register_evidence_tools(mcp, client_factory)


def register_evidence_tools(mcp: FastMCP, client_factory: ClientFactory | None) -> list[str]:
    """Allow offline use of the catalog without providing an HTTP client."""

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Published review knowledge", readOnlyHint=True, openWorldHint=False
        )
    )
    async def search_review_knowledge(
        query: Annotated[str, Field(min_length=1, max_length=200, pattern=r"\S")],
        limit: Annotated[int, Field(ge=1, le=10)] = 4,
        table_line: Annotated[int, Field(ge=1)] | None = None,
        evidence_only: bool = False,
        outcome: Literal["checked_subset", "needs_source_review", "no_addressable_table"]
        | None = None,
        review_step: Literal[
            "verify_measurement",
            "identify_paper",
            "confirm_edition",
            "check_cited_page",
            "locate_reference",
            "find_original_table",
        ]
        | None = None,
        passage_kind: Literal["all", "method", "question", "evaluation", "limitations", "overview"]
        | None = None,
        table_kind: Literal[
            "paired", "grouped", "uncertainty", "footnote", "interval", "formatted", "scalar"
        ]
        | None = None,
        offset: Annotated[int, Field(ge=0)] = 0,
    ) -> dict[str, Any]:
        """Search the offline editorial index by topic, arXiv ID or slug. For table rows,
        pass the exact slug as query and a returned line as table_line. Use evidence_only
        for tables with source-checked comparison groups. Only listed member cells are
        checked. Use * and next_offset to page through the catalog. Search by DOI,
        dataset or metric. Use review_step to locate pending source checks, outcome
        for review status and table_kind for the table layout. In grouped
        tables use the returned line keys, never fill blank labels from a previous row.
        For non-numeric evidence, use passage_kind="all" or a specific reading purpose.
        Excerpts are editorial text, not verified claims or input for a delta.
        Extracted terms are editorial hints only. Shared tags and
        links do not imply scientific agreement. Cite the review and check the original.
        """
        if table_line is not None:
            if offset or outcome or table_kind or passage_kind or review_step:
                raise ValueError("단일 표 조회에는 목록용 필터나 offset을 사용할 수 없습니다.")
            return review_table(query, table_line, evidence_only=evidence_only)
        return search_knowledge(
            query,
            limit,
            evidence_only=evidence_only,
            offset=offset,
            outcome=outcome,
            review_step=review_step,
            table_kind=table_kind,
            passage_kind=passage_kind,
        )

    @mcp.tool(annotations=ToolAnnotations(title="Compare paper results", readOnlyHint=True))
    async def compare_papers(
        observations: Annotated[list[Observation], Field(min_length=2, max_length=8)],
        mode: Literal["evidence", "scenario"] = "evidence",
        direction: Literal["higher", "lower"] | None = None,
        statistic: Literal["mean"] | None = None,
        target: Annotated[str, Field(min_length=1, max_length=500)] | None = None,
        minimum_gain: Annotated[
            float,
            Field(
                ge=0,
                allow_inf_nan=False,
                description="User-defined minimum improvement, in difference units (%p for %).",
            ),
        ]
        | None = None,
        recover_baseline: StrictBool = False,
    ) -> dict[str, Any]:
        """Compare each observation to the first baseline. Use get_review_evidence cell
        IDs or exact search_review_knowledge table coordinates. Copy controls only from
        sources. For editorial checks select two members of one group, holding its
        row or column fixed. State original_table, source URL and caveat. Leave unknown
        controls null.
        Set component on each paired observation to the exact same name in checks.
        Never split slash values without an explicit checked component.
        For checked mean ± SD observations, set statistic="mean" only to compare
        reported means. State SD and run count, without a significance or pass claim.
        Use scenario only for an explicitly requested what-if, never to bypass a mismatch.
        recover_baseline=true can find an unpinned method in the candidate's checked
        group. Report recovery separately and retain the original hold.
        Editorial data are transcribed, never independent replication.
        """
        if minimum_gain is not None and direction is None:
            raise ValueError("최소 개선폭을 평가하려면 지표의 방향을 지정하세요.")
        sessions = {item.session_id for item in observations if item.session_id}
        cache = {}
        if sessions:
            if client_factory is None:
                raise ValueError("개인 리뷰 비교에는 집현전 로그인이 필요합니다.")
            async with await client_factory() as client:
                for sid in sorted(sessions):
                    cache[sid] = await review_evidence(client, sid)
        rows = [
            _observation(item, cache.get(item.session_id or "", []), statistic)
            for item in observations
        ]
        comparisons = [
            {"index": i, **_compare(rows[0], row, mode)} for i, row in enumerate(rows[1:], 1)
        ]
        for result in comparisons:
            expected = rows[0]["expected_direction"] or rows[result["index"]]["expected_direction"]
            if direction and direction != expected:
                result["expected_direction"] = expected
                result["direction_warning"] = "unknown" if not expected else "conflicting"
                continue
            if result["status"] == "conditional" and direction:
                gain = result["difference"] * (1 if direction == "higher" else -1)
                result["improvement"] = gain
                if minimum_gain is not None and statistic is None:
                    result["meets_declared_threshold"] = gain >= minimum_gain
        methods = [
            r["source"].get("method_label") or r["source"].get("method") or r["source"].get("row")
            for r in rows
        ]
        controls = rows[0]["conditions"]
        issues = sorted(
            {key for r in comparisons for k in ("missing", "mismatched") for key in r.get(k, [])}
        )
        response: dict[str, Any] = {
            "observations": rows,
            "comparisons": comparisons,
            "baseline_index": 0,
            "mode": mode,
            "assumptions": (
                "Hypothetical controls. Do not present as measured evidence."
                if mode == "scenario"
                else "Table metadata or cited editorial annotation. No replication implied."
            ),
            "experiment": {
                "target": target,
                "controls": controls,
                "resolve_before_trial": issues,
                "baseline": methods[0],
                "candidates": methods[1:],
                "metric": rows[0]["metric"],
                "unit": rows[0]["unit"],
                "direction": direction,
                "minimum_gain": minimum_gain,
                "record": [
                    "paired results on the same examples",
                    "failure cases",
                    "p95 latency",
                    "build cost",
                    "peak memory",
                ],
            },
        }
        if (
            recover_baseline
            and mode == "evidence"
            and not sessions
            and len(rows) == 2
            and comparisons[0]["status"] == "not_comparable"
        ):
            response["recovery"] = _recover_baseline(
                observations[0], rows[0], rows[1], comparisons[0]
            )
        return response

    return ["search_review_knowledge", "compare_papers"]
