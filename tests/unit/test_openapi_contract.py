"""Regression tests for the upstream REST/OpenAPI compatibility gate."""

from __future__ import annotations

import ast
import copy
import json
from pathlib import Path
from typing import Any, cast

from jiphyeonjeon_mcp.openapi_contract import validate_openapi_contract
from scripts.check_upstream_source_contract import _model_fields

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "upstream-openapi-contract.json"


def _fixture() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(FIXTURE.read_text(encoding="utf-8")))


def test_checked_in_openapi_fixture_matches_mcp_contract() -> None:
    assert validate_openapi_contract(_fixture()) == []


def test_contract_gate_detects_removed_operation() -> None:
    document = copy.deepcopy(_fixture())
    del document["paths"]["/api/deep-review/report/{session_id}"]["get"]

    errors = validate_openapi_contract(document)

    assert any("GET /api/deep-review/report/{session_id}" in error for error in errors)


def test_contract_gate_detects_renamed_request_field_through_ref() -> None:
    document = copy.deepcopy(_fixture())
    properties = document["components"]["schemas"]["SearchRequest"]["properties"]
    properties["limit"] = properties.pop("max_results")

    errors = validate_openapi_contract(document)

    assert any("POST /api/search" in error and "max_results" in error for error in errors)


def test_workspace_is_optional_but_must_offer_a_complete_contract() -> None:
    document = _fixture()
    path = "/api/me/research-projects/{project_id}/workspace"
    del document["paths"][path + "/agent/workflow"]
    del document["paths"][path + "/agent/logic/check"]
    del document["paths"][path + "/agent/benchmarks"]
    del document["paths"][path + "/agent/runs"]
    del document["paths"][path + "/agent"]
    del document["paths"][path + "/agent/review"]
    del document["paths"][path + "/query"]
    assert validate_openapi_contract(document) == [f"missing operation: POST {path}/query"]
    del document["paths"][path]
    assert validate_openapi_contract(document) == []

    document = _fixture()
    del document["components"]["schemas"]["Notebook"]["properties"]["document_ids"]
    assert validate_openapi_contract(document) == [
        f"PUT {path} request schema missing fields: document_ids"
    ]


def test_optional_proposals_need_a_full_workspace_and_fixed_approval_boundary() -> None:
    path = "/api/me/research-projects/{project_id}/workspace"
    document = _fixture()
    del document["paths"][path + "/agent/workflow"]
    del document["paths"][path + "/agent/logic/check"]
    del document["paths"][path + "/agent/benchmarks"]
    del document["paths"][path + "/agent/runs"]
    del document["paths"][path + "/agent"]
    assert validate_openapi_contract(document) == [f"missing operation: GET {path}/agent"]
    del document["paths"][path + "/agent/review"]
    assert validate_openapi_contract(document) == []

    document = _fixture()
    del document["components"]["schemas"]["ReviewRequest"]["properties"]["use_ai"]
    assert validate_openapi_contract(document) == [
        f"POST {path}/agent/review request schema missing fields: use_ai"
    ]
    document = _fixture()
    del document["paths"][path]
    del document["paths"][path + "/query"]
    assert len(validate_openapi_contract(document)) == 3


def test_source_contract_includes_fields_from_local_base_models() -> None:
    tree = ast.parse("""
class Versioned(BaseModel):
    revision: int
class ReviewRequest(Versioned):
    goal: str
class Confirmation(Versioned):
    confirm: bool
""")
    assert _model_fields(tree, "ReviewRequest") == {"revision", "goal"}


def test_optional_experiment_history_needs_read_only_operation_and_proposal_support() -> None:
    path = "/api/me/research-projects/{project_id}/workspace/agent"
    document = _fixture()
    del document["paths"][path + "/runs"]["get"]
    assert validate_openapi_contract(document) == [f"missing operation: GET {path}/runs"]
    del document["paths"][path + "/runs"]
    assert validate_openapi_contract(document) == [f"missing operation: GET {path}/runs"]
    del document["paths"][path + "/benchmarks"]
    assert validate_openapi_contract(document) == []
    document = _fixture()
    del document["paths"][path]
    del document["paths"][path + "/review"]
    assert validate_openapi_contract(document) == [
        f"missing operation: GET {path}",
        f"missing operation: POST {path}/review",
    ]


def test_optional_benchmark_monitor_requires_an_existing_readable_experiment_contract() -> None:
    path = "/api/me/research-projects/{project_id}/workspace/agent"
    document = _fixture()
    del document["paths"][path + "/benchmarks"]["get"]
    assert validate_openapi_contract(document) == [f"missing operation: GET {path}/benchmarks"]
    del document["paths"][path + "/benchmarks"]
    assert validate_openapi_contract(document) == []


def test_optional_logic_reads_an_agent_without_requiring_search_execution() -> None:
    root = "/api/me/research-projects/{project_id}/workspace/agent"
    document = _fixture()
    del document["paths"][root + "/benchmarks"]
    del document["paths"][root + "/runs"]
    assert validate_openapi_contract(document) == []
    del document["components"]["schemas"]["ArgumentRequest"]["properties"]["revision"]
    assert validate_openapi_contract(document) == [
        f"POST {root}/logic/check request schema missing fields: revision"
    ]
    del document["paths"][root + "/logic/check"]
    assert validate_openapi_contract(document) == []


def test_logic_contract_follows_the_imported_revision_model_only() -> None:
    agent = ast.parse("class Versioned(BaseModel):\n    revision: int\n")
    statement = "class ArgumentRequest(Versioned):\n    title: str\n"
    assert _model_fields(ast.parse(statement), "ArgumentRequest", agent=agent) == {"title"}
    logic = ast.parse("from .research_agent import Versioned\n" + statement)
    assert _model_fields(logic, "ArgumentRequest", agent=agent) == {"title", "revision"}


def test_optional_workflow_requires_a_bound_scope_without_exposing_advance() -> None:
    path = "/api/me/research-projects/{project_id}/workspace/agent/workflow"
    document = _fixture()
    assert path + "/advance" not in document["paths"]
    for key in ("revision", "project_revision", "goal", "source_keys", "sources"):
        del document["components"]["schemas"]["WorkflowRequest"]["properties"][key]
    assert validate_openapi_contract(document) == [
        f"POST {path} request schema missing fields: goal, project_revision, revision, "
        "source_keys, sources"
    ]
    del document["paths"][path]
    assert validate_openapi_contract(document) == []


def test_optional_manuscript_requires_every_operation_the_adapter_calls() -> None:
    path = "/api/me/research-projects/{project_id}/manuscript"
    document = _fixture()
    del document["components"]["schemas"]["Round"]["properties"]["findings"]
    assert validate_openapi_contract(document) == [
        f"POST {path}/rounds request schema missing fields: findings"
    ]
    document = _fixture()
    del document["paths"][path + "/rubric"]
    del document["paths"]["/api/documents/{document_id}/pages/{page}"]
    assert validate_openapi_contract(document) == [
        f"missing operation: GET {path}/rubric",
        "missing operation: GET /api/documents/{document_id}/pages/{page}",
    ]
    # Older servers have a document store but no manuscript record.
    del document["paths"][path]
    del document["paths"][path + "/rounds"]
    assert validate_openapi_contract(document) == []
