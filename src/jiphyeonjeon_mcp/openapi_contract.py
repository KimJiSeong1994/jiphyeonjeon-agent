"""Semantic OpenAPI gate for the REST operations used by MCP tools."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class OperationRequirement:
    method: str
    path: str
    request_fields: frozenset[str] = frozenset()
    response_fields: frozenset[str] = frozenset()


REQUIRED_OPERATIONS: tuple[OperationRequirement, ...] = (
    OperationRequirement(
        "get",
        "/api/version",
        response_fields=frozenset({"version", "capabilities", "mcp_min_client"}),
    ),
    OperationRequirement(
        "post",
        "/api/search",
        request_fields=frozenset({"query", "max_results", "year_start", "year_end"}),
    ),
    OperationRequirement("get", "/api/papers/{paper_id}"),
    OperationRequirement(
        "post",
        "/api/deep-review",
        request_fields=frozenset({"paper_ids", "num_researchers", "fast_mode"}),
    ),
    OperationRequirement("get", "/api/deep-review/status/{session_id}"),
    OperationRequirement("get", "/api/deep-review/report/{session_id}"),
    OperationRequirement("get", "/api/deep-review/verification/{session_id}"),
    OperationRequirement("get", "/api/me/research-projects"),
    OperationRequirement(
        "post",
        "/api/me/research-projects",
        request_fields=frozenset({"name", "goal", "findings", "conflicts", "questions", "entries"}),
    ),
    OperationRequirement(
        "put",
        "/api/me/research-projects/{project_id}",
        request_fields=frozenset({"name", "goal", "findings", "conflicts", "questions", "entries"}),
    ),
    OperationRequirement("get", "/api/bookmarks"),
    OperationRequirement(
        "post",
        "/api/bookmarks/from-paper",
        request_fields=frozenset(
            {"title", "authors", "year", "venue", "arxiv_id", "doi", "topic", "tags", "context"}
        ),
    ),
    OperationRequirement("delete", "/api/bookmarks/{bookmark_id}"),
    OperationRequirement(
        "post",
        "/api/bookmarks/{bookmark_id}/citation-tree",
        request_fields=frozenset({"depth", "max_per_direction"}),
    ),
    OperationRequirement(
        "post",
        "/api/curricula/generate",
        request_fields=frozenset({"topic", "difficulty", "num_modules"}),
    ),
    OperationRequirement(
        "post",
        "/api/autofigure/method-to-svg",
        request_fields=frozenset({"method_text", "paper_title", "optimize_iterations"}),
    ),
    OperationRequirement(
        "post",
        "/api/blog/posts",
        request_fields=frozenset(
            {"title", "content", "excerpt", "tags", "thumbnail_url", "published", "category"}
        ),
    ),
    OperationRequirement(
        "put",
        "/api/blog/posts/{post_id}",
        request_fields=frozenset(
            {
                "title",
                "content",
                "excerpt",
                "tags",
                "thumbnail_url",
                "slug",
                "published",
                "category",
            }
        ),
    ),
)


GRAPH_OPERATIONS = (
    OperationRequirement(
        "post",
        "/api/search/kci-citations",
        request_fields=frozenset({"kci_id", "query", "direction", "limit", "max_hops", "doi_only"}),
    ),
    OperationRequirement(
        "post",
        "/api/deep-search",
        request_fields=frozenset({"query", "max_results", "graph_agentic", "save_papers"}),
    ),
)

_WORKSPACE = "/api/me/research-projects/{project_id}/workspace"
WORKSPACE_OPERATIONS = (
    OperationRequirement("get", _WORKSPACE),
    OperationRequirement(
        "put",
        _WORKSPACE,
        request_fields=frozenset(
            {
                "cards",
                "document_ids",
                "hypothesis",
                "baseline",
                "controls",
                "success_criteria",
                "decision",
            }
        ),
    ),
    OperationRequirement(
        "post", _WORKSPACE + "/query", request_fields=frozenset({"question", "sources"})
    ),
)
RESEARCH_AGENT_OPERATIONS = (
    OperationRequirement("get", _WORKSPACE + "/agent"),
    OperationRequirement(
        "post",
        _WORKSPACE + "/agent/review",
        request_fields=frozenset(
            {
                "revision",
                "source_keys",
                "goal",
                "direction",
                "minimum_gain",
                "repetitions",
                "use_ai",
            }
        ),
    ),
)

RESEARCH_RUNS = OperationRequirement("get", _WORKSPACE + "/agent/runs")
RESEARCH_BENCHMARKS = OperationRequirement("get", _WORKSPACE + "/agent/benchmarks")
RESEARCH_WORKFLOW = OperationRequirement(
    "post",
    _WORKSPACE + "/agent/workflow",
    request_fields=frozenset(
        {
            "revision",
            "project_revision",
            "goal",
            "source_keys",
            "sources",
            "semantic",
            "use_experiment",
            "benchmark_id",
            "direction",
            "minimum_gain",
            "repetitions",
        }
    ),
)
RESEARCH_LOGIC = OperationRequirement(
    "post",
    _WORKSPACE + "/agent/logic/check",
    request_fields=frozenset(
        {"revision", "title", "labels", "premises", "conclusion", "benchmark_id"}
    ),
)

_MANUSCRIPT = "/api/me/research-projects/{project_id}/manuscript"
MANUSCRIPT_OPERATIONS = (
    OperationRequirement("get", _MANUSCRIPT),
    OperationRequirement(
        "put",
        _MANUSCRIPT,
        request_fields=frozenset(
            {"document_id", "profile", "message", "claims", "checklist", "responses", "blind"}
        ),
    ),
    OperationRequirement("get", _MANUSCRIPT + "/rubric"),
    OperationRequirement(
        "post",
        _MANUSCRIPT + "/rounds",
        request_fields=frozenset({"revision", "confirm", "team", "label", "summary", "findings"}),
    ),
    # The draft text itself lives in the document store.
    OperationRequirement(
        "post", "/api/documents", request_fields=frozenset({"title", "pages", "page_count"})
    ),
    OperationRequirement("get", "/api/documents/{document_id}/pages/{page}"),
    OperationRequirement("delete", "/api/documents/{document_id}"),
)


def _resolve_schema(document: dict[str, Any], schema: Any) -> dict[str, Any]:
    if not isinstance(schema, dict):
        return {}
    reference = schema.get("$ref")
    if not isinstance(reference, str):
        return schema
    if not reference.startswith("#/"):
        return {}
    current: Any = document
    for part in reference[2:].split("/"):
        if not isinstance(current, dict):
            return {}
        current = current.get(part.replace("~1", "/").replace("~0", "~"))
    return current if isinstance(current, dict) else {}


def _json_schema(content: Any, document: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(content, dict):
        return {}
    media = content.get("application/json")
    if not isinstance(media, dict):
        return {}
    return _resolve_schema(document, media.get("schema"))


def _request_schema(operation: dict[str, Any], document: dict[str, Any]) -> dict[str, Any]:
    request_body = operation.get("requestBody")
    if not isinstance(request_body, dict):
        return {}
    request_body = _resolve_schema(document, request_body)
    return _json_schema(request_body.get("content"), document)


def _response_schema(operation: dict[str, Any], document: dict[str, Any]) -> dict[str, Any]:
    responses = operation.get("responses")
    if not isinstance(responses, dict):
        return {}
    response = responses.get("200") or responses.get("201")
    if not isinstance(response, dict):
        return {}
    response = _resolve_schema(document, response)
    return _json_schema(response.get("content"), document)


def _missing_fields(schema: dict[str, Any], expected: frozenset[str]) -> list[str]:
    properties = schema.get("properties")
    actual = set(properties) if isinstance(properties, dict) else set()
    return sorted(expected - actual)


def validate_openapi_contract(document: dict[str, Any]) -> list[str]:
    """Return human-readable compatibility errors; an empty list means compatible."""
    errors: list[str] = []
    paths = document.get("paths")
    if not isinstance(paths, dict):
        return ["OpenAPI document has no paths object"]

    # Legacy servers omit project_evidence entirely. If a workspace is exposed,
    # it must support the complete read, select and revision-checked write flow.
    operations = REQUIRED_OPERATIONS
    if GRAPH_OPERATIONS[0].path in paths:
        operations += GRAPH_OPERATIONS
    has_benchmarks = RESEARCH_BENCHMARKS.path in paths
    has_runs = has_benchmarks or RESEARCH_RUNS.path in paths
    has_logic = RESEARCH_LOGIC.path in paths
    has_workflow = RESEARCH_WORKFLOW.path in paths
    has_agent = (
        has_workflow
        or has_logic
        or has_runs
        or any(req.path in paths for req in RESEARCH_AGENT_OPERATIONS)
    )
    if has_agent or any(req.path in paths for req in WORKSPACE_OPERATIONS):
        operations += WORKSPACE_OPERATIONS
    if has_agent:
        operations += RESEARCH_AGENT_OPERATIONS
    if has_runs:
        operations += (RESEARCH_RUNS,)
    if has_benchmarks:
        operations += (RESEARCH_BENCHMARKS,)
    if has_logic:
        operations += (RESEARCH_LOGIC,)

    if has_workflow:
        operations += (RESEARCH_WORKFLOW,)

    if any(req.path in paths for req in MANUSCRIPT_OPERATIONS if req.path.startswith(_MANUSCRIPT)):
        operations += MANUSCRIPT_OPERATIONS

    for requirement in operations:
        path_item = paths.get(requirement.path)
        operation = path_item.get(requirement.method) if isinstance(path_item, dict) else None
        label = f"{requirement.method.upper()} {requirement.path}"
        if not isinstance(operation, dict):
            errors.append(f"missing operation: {label}")
            continue
        if requirement.request_fields:
            missing = _missing_fields(
                _request_schema(operation, document), requirement.request_fields
            )
            if missing:
                errors.append(f"{label} request schema missing fields: {', '.join(missing)}")
        if requirement.response_fields:
            missing = _missing_fields(
                _response_schema(operation, document), requirement.response_fields
            )
            if missing:
                errors.append(f"{label} response schema missing fields: {', '.join(missing)}")
    return errors
