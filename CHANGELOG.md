# Changelog

## v0.1.15 — 2027-01-02

- Add five capability-gated manuscript tools for servers advertising
  `research_manuscript`: `get_project_manuscript`, `read_manuscript_pages`,
  `get_review_rubric`, `save_project_manuscript` and `save_manuscript_review`.
  The two save tools require explicit confirmation.
- Add the `/jh:advisor-review` and `/jh:peer-review` skills. The user's agent
  runs the review roles and writes the findings. The server stores each round
  and rejects a finding whose quote is not in the draft word for word.
- Report the HTTP status of a failed request in the error data so a skill can
  tell a revision conflict from a rejected quote.

## v0.1.14 — 2027-01-01

- Add the capability-gated, read-only `plan_project_research` tool for a
  selected project and workspace revision. Check sources, measurements
  and completed benchmarks together and return the next review action.
- Validate source scope, paired comparisons and the benchmark criteria
  before returning the receipt. Keep excerpts and experiment details
  out of default responses.
- Preserve the web approval flow for linking evidence, staging a proposal
  and applying a reviewed experiment plan.

## v0.1.13 — 2027-01-01

- Add optional public graph search and KCI citation tracing for authenticated
  servers advertising the `graph_agentic` capability. Validate excerpts,
  directed paths and source references before returning results.
- Allow callers to request a checked same-table baseline when a comparison is
  withheld. Keep the original judgment and return the alternative separately.

## v0.1.12 — 2027-01-01

- Add five capability-gated tools for research proposals, experiments, retrieval
  benchmarks and argument checks. The web workspace handles approval and execution.
- Support opt-in local semantic search over selected private evidence and identify
  fallback to term matching. Preserve compatibility with earlier server capabilities.
- Validate the official paired comparison and exploratory Korean near-tie results
  separately. Keep per-question evidence and evaluation files out of tool summaries.
- Provide a repository script for preparing de-identified studies with independent
  judgments. Synthetic or disputed reviews cannot produce researcher evaluation CSVs.

## v0.1.11 — 2027-01-01

- Read and query the private project evidence workspace and save evidence or decisions
  with explicit confirmation. Registration requires both project capabilities.
- Keep paired measurements and experiment snapshots private by default. Preserve the
  original trial values and historical decisions when editing notes or adding evidence.
- Register the stdio server and install skills for Codex, Claude Code or both.
  Existing environment-based starts and the default Claude setup remain supported.
- Use `--offline` for bundled review search and comparisons without a login or API calls.
- Keep installed account tokens out of client command lines and project configuration.
  The installer stores them in private per-client files under `~/.config/jiphyeonjeon-mcp`.

## v0.1.10 — 2026-12-31

- Find line-addressed editorial excerpts for all 261 reviews, including 55 without
  usable numeric tables. Filter the 174 pending reviews by their next source check.
- Check 971 cells from 57 tables in 32 papers, covering 1,079 measurements.
  Require a named component for paired values. Preserve source exclusions in both
  comparison modes, including conflicting reports and incompatible protocols.
- Require MCP 1.30 or newer within 1.x. Refresh the uv lock and constrain its existing
  AnyIO, certifi, cryptography and PyJWT dependencies.

## v0.1.9 — 2026-12-31

- Index 791 tables from 261 public reviews. Use outcome and table_kind to find remaining
  reviews, repeated row labels, intervals, footnotes and uncertainty expressions.
- Validate 755 transcribed cells across 43 tables from 21 papers. Preserve line keys for
  repeated labels and explicitly checked group coordinates, including cost measurements.
- Compare reported means only when selected explicitly and supported by the source.
  Preserve the standard deviation and run count. Defer significance and threshold decisions.
- Block comparisons for flagged planning values and unchecked grouped rows in either mode.

## v0.1.8 — 2026-12-31

- Read paginated review evidence with source locations, verification methods and conflicting claims.
- Compare measurements from review sessions and a bundled index of 261 public reviews. Evidence mode
  checks conditions and units. Scenario mode reports explicitly hypothetical comparisons.
- Added the research decision skill and project tools for reading and recording decisions.
  Projects require the server's research_projects capability. The existing read-only fallback is unchanged.
- The bundled catalog includes 561 source-checked cells across 28 tables. This checks the published
  numbers against the paper and does not establish independent replication.
- Distributed through GitHub Releases and source installs.

## v0.1.7 — 2026-12-28

Search arguments that carry the caller's intent, and key indicators for answers.

- `search_papers` accepts `author`, `sort_by` and `criteria`. Criteria reorder the fetched
  candidates without narrowing them, and `criteria_applied` reports whether they shaped the order.
- The tool description explains how to express a request through arguments (exact-title, arXiv ID
  and DOI lookups, author surname, a year filter for recent work, English keywords) and asks the
  client to check each returned paper against the user's conditions, searching at most three times.
- Added the `/jh:find-papers` skill for condition-aware paper search.
- `search_papers` returns `answer_brief` with coverage, the known year range and same-source,
  same-year citation comparisons. `get_review_report` returns `answer_brief` with verified metrics,
  comparisons and cautions.
- Full-pipeline searches use a 120s timeout, and a per-call timeout no longer shortens a longer
  `JIPHYEONJEON_TIMEOUT`.
- `author` and `criteria` take full effect on backends that include the 2026-12-27 search update.
  An older backend drops `criteria`, which is reported as `criteria_applied: false`.
- Distribution remains GitHub Release/source-install only; this release does not publish to PyPI.

## v0.1.6 — 2026-09-06

Privacy-bounded MCP usage measurement.

- Added best-effort tool lifecycle telemetry with per-invocation identifiers, terminal outcomes,
  and durations. Telemetry never contains tool arguments, results, bearer tokens, or user IDs.
- Propagated invocation, tool, and client claim headers to related backend requests without
  sharing context between concurrent calls.
- Covered local tools and pre-handler schema failures at the FastMCP call boundary, including
  cancellation outcomes.
- Kept measurement fail-open through a bounded queue, short delivery timeout, no retries, and
  automatic fallback for backends that do not expose the telemetry endpoint.
- Added `JIPHYEONJEON_USAGE_TELEMETRY=0` as an explicit opt-out. Existing adapters remain
  compatible and continue without tool-level measurement.
- Distribution remains GitHub Release/source-install only; this release does not publish to PyPI.

## v0.1.5 — 2026-08-10

Runtime and upstream-contract stabilization.

- Added semantic OpenAPI contract validation to PR CI and a configuration-gated nightly live
  contract check.
- Added a nightly stdio E2E workflow with strict-input checks and opt-in, self-cleaning writes.
- Made all 14 MCP tools reject unknown arguments and advertise
  `additionalProperties: false`.
- Added read-only `check_blog_draft` preflight and unpublished `update_blog_draft`; paper-review
  mutations now stop before HTTP when citability checks fail unless explicitly overridden.
- Reused one authenticated HTTP connection pool per MCP server lifespan and closed it on shutdown.
- Moved the advisory GitHub release check off the readiness-critical startup path.

## v0.1.4 — 2026-08-10

MCP/API contract completion and consistency hardening.

- Added `get_review_report` so deep-review workflows complete entirely through MCP.
- Added direct search-result metadata support to `add_bookmark`, avoiding index lookup failures
  after default fast searches.
- Made successful capability responses authoritative, enforced `mcp_min_client`, and reduced the
  unavailable/legacy fallback to public read-only tools.
- Deduplicated flattened search results while preserving backend quality and timing metadata.
- Aligned bundled skills, runtime server version, README contracts, and distribution guidance.

## v0.1.3 — 2026-06-18

Agent discoverability & distribution. No behavior change — tool signatures,
request/response shapes, and the web UI are untouched.

### Changed
- Tool docstrings rewritten action/trigger-first (Korean + English) so MCP
  clients map natural-language intent to the right tool more reliably.
- All 11 tools now carry `ToolAnnotations` (`title`, `readOnlyHint`,
  `destructiveHint`, `idempotentHint`); `remove_bookmark` flagged destructive.

### Added
- `server.json` — manifest for the official MCP Registry (schema 2025-12-11,
  PyPI / stdio).
- `CITATION.cff` — citable software metadata (GitHub "Cite this repository").
- `docs/strategy/` and `docs/distribution/` — SEO·GEO strategy plus MCP
  Registry publishing, awesome-list, and website `llms.txt` guides.
- README: PyPI ownership marker (`mcp-name`) and agent-native positioning.

## v0.1.0 — 2026-04-21

Initial release.

### Features
- 11 MCP tools wrapping 집현전 FastAPI:
  `search_papers`, `get_paper`, `start_review`, `get_review_status`,
  `list_bookmarks`, `add_bookmark`, `remove_bookmark`, `create_curriculum`,
  `explore_related`, `generate_figure`, `create_blog_draft`.
- 5 Claude Code skills in `skills/` (review-paper, build-curriculum,
  daily-digest, draft-blog, explore).
- Capability negotiation via `GET /api/version` with baseline-fallback for
  pre-MCP-aware 집현전 servers (registers 9 of 11 tools).
- Stdio transport only. JWT Bearer auth via `JIPHYEONJEON_TOKEN` env var
  (`SecretStr` — never logged).
- Path-traversal defense on all URL-embedded ids.
- Backend-error prompt-injection defense: error messages wrapped in an
  explicit `[backend said: ...]` frame with control chars stripped.

### Backend additions
- `GET /api/papers/{paper_id}` — single-paper lookup.
- `GET /api/version` — capability map for MCP client negotiation.

### Tests
- 47 unit tests covering auth translation, HTTP client, capability probe,
  tool registration, contract verification, id validation.
