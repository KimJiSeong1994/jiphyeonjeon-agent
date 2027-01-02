"""Extract the MCP-facing contract from PaperReview FastAPI source and validate it.

This is the nightly fallback while the hosted service does not expose OpenAPI.
It intentionally uses only Python's AST and never imports the backend, whose app
startup has heavyweight runtime dependencies and side effects.
"""

from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jiphyeonjeon_mcp.openapi_contract import validate_openapi_contract


@dataclass(frozen=True)
class SourceOperation:
    file: str
    router_name: str
    method: str
    route: str
    model: str | None = None
    response_model: bool = False


OPERATIONS: tuple[SourceOperation, ...] = (
    SourceOperation("api_server.py", "app", "get", "/api/version", "VersionResponse", True),
    SourceOperation("routers/search.py", "router", "post", "/search", "SearchRequest"),
    SourceOperation("routers/papers.py", "router", "get", "/papers/{paper_id}"),
    SourceOperation("routers/reviews.py", "router", "post", "/deep-review", "DeepReviewRequest"),
    SourceOperation("routers/reviews.py", "router", "get", "/deep-review/status/{session_id}"),
    SourceOperation("routers/reviews.py", "router", "get", "/deep-review/report/{session_id}"),
    SourceOperation(
        "routers/reviews.py", "router", "get", "/deep-review/verification/{session_id}"
    ),
    SourceOperation("routers/research_projects.py", "router", "get", ""),
    SourceOperation("routers/research_projects.py", "router", "post", "", "ProjectBody"),
    SourceOperation(
        "routers/research_projects.py", "router", "put", "/{project_id}", "ProjectBody"
    ),
    SourceOperation("routers/bookmarks.py", "router", "get", "/bookmarks"),
    SourceOperation(
        "routers/bookmarks.py",
        "router",
        "post",
        "/bookmarks/from-paper",
        "BookmarkFromPaperRequest",
    ),
    SourceOperation("routers/bookmarks.py", "router", "delete", "/bookmarks/{bookmark_id}"),
    SourceOperation(
        "routers/exploration.py",
        "router",
        "post",
        "/bookmarks/{bookmark_id}/citation-tree",
        "CitationTreeRequest",
    ),
    SourceOperation(
        "routers/curriculum.py",
        "router",
        "post",
        "/curricula/generate",
        "CurriculumGenerateRequest",
    ),
    SourceOperation(
        "routers/autofigure.py",
        "router",
        "post",
        "/method-to-svg",
        "MethodToSvgRequest",
    ),
    SourceOperation("routers/blog.py", "router", "post", "/posts", "PostCreateRequest"),
    SourceOperation("routers/blog.py", "router", "put", "/posts/{post_id}", "PostUpdateRequest"),
)


GRAPH_OPERATIONS = (
    SourceOperation(
        "routers/search.py", "router", "post", "/search/kci-citations", "KciCitationRequest"
    ),
    SourceOperation("routers/search.py", "router", "post", "/deep-search", "DeepSearchRequest"),
)

WORKSPACE_OPERATIONS = (
    SourceOperation("routers/project_workspace.py", "router", "get", ""),
    SourceOperation("routers/project_workspace.py", "router", "put", "", "Notebook"),
    SourceOperation("routers/project_workspace.py", "router", "post", "/query", "EvidenceQuery"),
)
RESEARCH_AGENT_OPERATIONS = (
    SourceOperation("routers/research_agent.py", "router", "get", ""),
    SourceOperation("routers/research_agent.py", "router", "post", "/review", "ReviewRequest"),
)
RESEARCH_RUNS_OPERATIONS = (SourceOperation("routers/research_runs.py", "router", "get", ""),)
RESEARCH_BENCHMARKS_OPERATIONS = (
    SourceOperation("routers/research_benchmarks.py", "router", "get", ""),
)
RESEARCH_WORKFLOW_OPERATIONS = (
    SourceOperation("routers/research_workflow.py", "router", "post", "", "WorkflowRequest"),
)
RESEARCH_LOGIC_OPERATIONS = (
    SourceOperation("routers/research_logic.py", "router", "post", "/check", "ArgumentRequest"),
)
MANUSCRIPT_OPERATIONS = (
    SourceOperation("routers/project_manuscript.py", "router", "get", ""),
    SourceOperation("routers/project_manuscript.py", "router", "put", "", "Record"),
    SourceOperation("routers/project_manuscript.py", "router", "get", "/rubric"),
    SourceOperation("routers/project_manuscript.py", "router", "post", "/rounds", "Round"),
    SourceOperation("routers/documents.py", "router", "post", "/documents", "DocumentBody"),
    SourceOperation(
        "routers/documents.py", "router", "get", "/documents/{document_id}/pages/{page}"
    ),
    SourceOperation("routers/documents.py", "router", "delete", "/documents/{document_id}"),
)
ME_ROUTERS = {
    "routers/project_manuscript.py": "project_manuscript_router",
    "routers/research_workflow.py": "research_workflow_router",
    "routers/research_logic.py": "research_logic_router",
    "routers/research_projects.py": "project_router",
    "routers/project_workspace.py": "workspace_router",
    "routers/research_agent.py": "research_agent_router",
    "routers/research_runs.py": "research_runs_router",
    "routers/research_benchmarks.py": "research_benchmarks_router",
}


def _call_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _router_prefix(tree: ast.Module, router_name: str) -> str:
    if router_name == "app":
        return ""
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        assigned_to_router = any(
            isinstance(target, ast.Name) and target.id == router_name for target in node.targets
        )
        if not assigned_to_router:
            continue
        if not isinstance(node.value, ast.Call) or _call_name(node.value.func) != "APIRouter":
            continue
        for keyword in node.value.keywords:
            if keyword.arg == "prefix" and isinstance(keyword.value, ast.Constant):
                return str(keyword.value.value)
    raise ValueError(f"could not find {router_name}=APIRouter(prefix=...) assignment")


def _decorated_function(
    tree: ast.Module, operation: SourceOperation
) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
                continue
            owner = decorator.func.value
            if not isinstance(owner, ast.Name) or owner.id != operation.router_name:
                continue
            if decorator.func.attr != operation.method or not decorator.args:
                continue
            route_arg = decorator.args[0]
            if isinstance(route_arg, ast.Constant) and route_arg.value == operation.route:
                return node
    return None


def _model_fields(tree: ast.Module, name: str, *, agent: ast.Module | None = None) -> set[str]:
    # Read fields inherited from same-file Pydantic models such as Versioned.revision.
    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    if agent is not None and any(
        isinstance(node, ast.ImportFrom)
        and node.module in ("research_agent", "routers.research_agent")
        and any(a.name == "Versioned" and not a.asname for a in node.names)
        for node in tree.body
    ):
        for base in agent.body:
            if isinstance(base, ast.ClassDef) and base.name == "Versioned":
                classes.setdefault(base.name, base)
    if name not in classes:
        raise ValueError(f"could not find model {name}")
    fields: set[str] = set()
    pending, visited = [name], set()
    while pending:
        current = pending.pop()
        if current in visited:
            continue
        visited.add(current)
        node = classes[current]
        fields.update(
            field.target.id
            for field in node.body
            if isinstance(field, ast.AnnAssign) and isinstance(field.target, ast.Name)
        )
        pending.extend(
            base.id for base in node.bases if isinstance(base, ast.Name) and base.id in classes
        )
    return fields


def _annotation_names(function: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    names: set[str] = set()
    for argument in (*function.args.posonlyargs, *function.args.args, *function.args.kwonlyargs):
        if argument.annotation is not None:
            names.update(
                node.id for node in ast.walk(argument.annotation) if isinstance(node, ast.Name)
            )
    return names


def _has_response_model(
    function: ast.FunctionDef | ast.AsyncFunctionDef, operation: SourceOperation
) -> bool:
    for decorator in function.decorator_list:
        if not isinstance(decorator, ast.Call):
            continue
        for keyword in decorator.keywords:
            if keyword.arg == "response_model" and _call_name(keyword.value) == operation.model:
                return True
    return False


def extract_contract(root: Path) -> tuple[dict[str, Any], list[str]]:
    document: dict[str, Any] = {
        "openapi": "3.1.0",
        "paths": {},
        "components": {"schemas": {}},
    }
    errors: list[str] = []
    trees: dict[str, ast.Module] = {}

    operations = OPERATIONS
    if (root / "app/SearchAgent/graph_research.py").is_file():
        operations += GRAPH_OPERATIONS
    # Servers predating project_evidence legitimately have no workspace router.
    if (root / "routers/project_workspace.py").is_file():
        operations += WORKSPACE_OPERATIONS
    if (root / "routers/research_agent.py").is_file():
        operations += RESEARCH_AGENT_OPERATIONS
    if (root / "routers/research_runs.py").is_file():
        operations += RESEARCH_RUNS_OPERATIONS
    if (root / "routers/research_benchmarks.py").is_file():
        operations += RESEARCH_BENCHMARKS_OPERATIONS
    if (root / "routers/research_logic.py").is_file():
        operations += RESEARCH_LOGIC_OPERATIONS
    if (root / "routers/research_workflow.py").is_file():
        operations += RESEARCH_WORKFLOW_OPERATIONS
    if (root / "routers/project_manuscript.py").is_file():
        operations += MANUSCRIPT_OPERATIONS
    for operation in operations:
        path = root / operation.file
        try:
            tree = trees.get(operation.file)
            if tree is None:
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                trees[operation.file] = tree
            prefix = _router_prefix(tree, operation.router_name)
            if mount := ME_ROUTERS.get(operation.file):
                parent = ast.parse((root / "routers/me.py").read_text(encoding="utf-8"))
                if not any(
                    isinstance(node, ast.Call)
                    and _call_name(node.func) == "include_router"
                    and node.args
                    and _call_name(node.args[0]) == mount
                    for node in ast.walk(parent)
                ):
                    raise ValueError(f"{mount} not mounted")
                prefix = _router_prefix(parent, "router") + prefix
        except (OSError, SyntaxError, ValueError) as exc:
            errors.append(f"{operation.file}: {exc}")
            continue

        function = _decorated_function(tree, operation)
        full_path = f"{prefix}{operation.route}"
        if function is None:
            errors.append(f"missing source route: {operation.method.upper()} {full_path}")
            continue

        operation_document: dict[str, Any] = {}
        if operation.model is not None:
            try:
                fields = _model_fields(
                    tree, operation.model, agent=trees.get("routers/research_agent.py")
                )
            except ValueError as exc:
                errors.append(f"{operation.file}: {exc}")
                continue
            schema_name = operation.model
            document["components"]["schemas"][schema_name] = {
                "type": "object",
                "properties": {field: {} for field in sorted(fields)},
            }
            schema_ref = {"$ref": f"#/components/schemas/{schema_name}"}
            if operation.response_model:
                if not _has_response_model(function, operation):
                    errors.append(
                        f"GET {full_path} no longer declares response_model={schema_name}"
                    )
                operation_document["responses"] = {
                    "200": {"content": {"application/json": {"schema": schema_ref}}}
                }
            else:
                if schema_name not in _annotation_names(function):
                    errors.append(
                        f"{operation.method.upper()} {full_path} no longer accepts {schema_name}"
                    )
                operation_document["requestBody"] = {
                    "content": {"application/json": {"schema": schema_ref}}
                }
        document["paths"].setdefault(full_path, {})[operation.method] = operation_document
    return document, errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("paperreview_root", type=Path)
    args = parser.parse_args()
    document, errors = extract_contract(args.paperreview_root)
    errors.extend(validate_openapi_contract(document))
    if errors:
        print("Upstream source contract drift detected:")
        for error in dict.fromkeys(errors):
            print(f"- {error}")
        return 1
    print("Upstream PaperReview source contract compatible")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
