"""Validate aggregate receipts before returning experimental claims to a model.

An explicit request for a result never authorizes the raw inputs, per-query audit,
provider settings or debug data. Each nested model projects only known fields.
"""

from __future__ import annotations

import math
from fractions import Fraction
from functools import lru_cache
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

_Count = Annotated[int, Field(ge=0)]
_Size = Annotated[int, Field(ge=1, le=5000)]
_Limit = Annotated[str, Field(pattern=r"^\+?[0-9]{1,15}(?:\.[0-9]{1,12})?$")]
_Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
_Verdict = Literal["met", "missed", "pending"]


def _check(ok: bool) -> None:
    if not ok:
        raise ValueError("inconsistent aggregate")


@lru_cache(maxsize=256)
def _cp_lower(successes: int, n: int) -> float:
    """Lower 97.5% Clopper–Pearson endpoint by direct binomial inversion, n <= 100."""
    if not successes:
        return 0.0
    low, high = 0.0, 1.0
    terms = [(k, math.comb(n, k)) for k in range(successes, n + 1)]
    for _ in range(42):
        x = (low + high) / 2
        tail = math.fsum(c * x**k * (1 - x) ** (n - k) for k, c in terms)
        if tail < 0.0125:
            low = x
        else:
            high = x
    return low


class _Aggregate(BaseModel):
    model_config = ConfigDict(
        extra="ignore", strict=True, allow_inf_nan=False, hide_input_in_errors=True
    )


class _Limits(_Aggregate):
    minimum_gain: _Limit
    max_null_drop: _Limit
    max_latency_increase: _Limit


def _percentage(n: int, size: int, unit: str = "%", *, signed: bool = False) -> str:
    hundredths = (abs(n) * 10000 + size // 2) // size
    sign = "-" if n < 0 else "+" if signed and n else ""
    if n and not hundredths:
        return f"{sign}0.01{unit} 미만"
    return sign + f"{hundredths // 100}.{hundredths % 100:02}".rstrip("0").rstrip(".") + unit


def relative_display(baseline: str, candidate: str) -> str | None:
    base = Fraction(baseline)
    if base <= 0:
        return None
    ratio = (Fraction(candidate) - base) / base
    return _percentage(ratio.numerator, ratio.denominator, signed=True)


class _Score(_Aggregate):
    count: _Size
    baseline_correct: _Count
    candidate_correct: _Count
    delta: str

    def check(self) -> None:
        _check(max(self.baseline_correct, self.candidate_correct) <= self.count)
        change = self.candidate_correct - self.baseline_correct
        _check(self.delta == _percentage(change, self.count, "%p", signed=True))

    def meets(self, goal: str) -> bool:
        return (self.candidate_correct - self.baseline_correct) * 100 >= Fraction(goal) * self.count


class _Slice(_Score):
    question_type: str
    baseline: str
    candidate: str

    def check(self) -> None:
        super().check()
        _check(self.baseline == _percentage(self.baseline_correct, self.count))
        _check(self.candidate == _percentage(self.candidate_correct, self.count))


class _Latency(_Aggregate):
    baseline_ms: _Limit
    candidate_ms: _Limit
    relative: str | None


class _ReplayResult(_Aggregate):
    dataset_version: str
    split: str
    count: _Size
    overall: _Slice
    slices: list[_Slice] = Field(min_length=1, max_length=20)
    latency: _Latency | None
    verdict: _Verdict
    reasons: list[str]
    limits: _Limits
    reference_sha256: _Hash
    predictions_sha256: _Hash

    def check(self) -> None:
        for part in [self.overall, *self.slices]:
            part.check()
        groups = {part.question_type: part for part in self.slices}
        _check(len(groups) == len(self.slices))
        _check(self.count == self.overall.count == sum(p.count for p in self.slices))
        _check(self.overall.baseline_correct == sum(p.baseline_correct for p in self.slices))
        _check(self.overall.candidate_correct == sum(p.candidate_correct for p in self.slices))
        failed = not self.overall.meets(self.limits.minimum_gain)
        null = groups.get("Null")
        if null:
            drop = null.baseline_correct - null.candidate_correct
            failed |= drop * 100 > Fraction(self.limits.max_null_drop) * null.count
        latency = self.latency
        pending = not null or not latency or Fraction(latency.baseline_ms) == 0
        if latency:
            base = Fraction(latency.baseline_ms)
            if base:
                ratio = (Fraction(latency.candidate_ms) - base) / base
                failed |= ratio * 100 > Fraction(self.limits.max_latency_increase)
            _check(latency.relative == relative_display(latency.baseline_ms, latency.candidate_ms))
        _check(self.verdict == ("missed" if failed else "pending" if pending else "met"))


class Replay(_Aggregate):
    baseline: str
    candidate: str
    result: _ReplayResult


class _Program(_Limits):
    title: str
    baseline: str
    candidate: str
    model_version: str
    router_version: str
    strategy: Literal["adaptive", "fixed"]
    thresholds: list[_Limit]
    max_candidates: _Size
    patience: _Size
    max_evaluations: _Count
    max_seconds: _Count


class _Manifest(_Aggregate):
    dataset_version: str
    explore_count: _Size
    confirm_count: _Size
    explore_digest: _Hash
    confirm_digest: _Hash
    reference_sha256: _Hash
    predictions_sha256: _Hash


class _Trial(_Score):
    threshold: _Limit
    routed: _Count
    null_delta: str = Field(pattern=r"^[+-]?[0-9]{1,3}(?:\.[0-9]{1,2})?%p$")
    baseline_ms: _Limit
    # Routing overhead can add one integer digit to two 15-digit input times.
    candidate_ms: str = Field(pattern=r"^[0-9]{1,16}(?:\.[0-9]{1,12})?$")
    latency_change: str
    verdict: _Verdict
    violations: list[str]
    reasons: list[str]
    kept: bool = False
    rationale: str = ""

    def check_trial(self, count: int, program: _Program, evaluator: str) -> None:
        self.check()
        _check(self.count == count and self.routed <= count)
        _check(self.threshold in program.thresholds)
        _check((self.verdict == "met") == (not self.violations))
        _check(self.latency_change == relative_display(self.baseline_ms, self.candidate_ms))
        if self.verdict == "met":
            _check(self.meets(program.minimum_gain))
            # Null group denominator is not exposed. Its display rounds to the nearest 0.01 pp.
            _check(
                Fraction(self.null_delta[:-2]) + Fraction(1, 200)
                >= -Fraction(program.max_null_drop)
            )
            if evaluator == "offline-routing-v2":
                _check(self.candidate_correct > self.baseline_correct)
            _check(
                (Fraction(self.candidate_ms) / Fraction(self.baseline_ms) - 1) * 100
                <= Fraction(program.max_latency_increase)
            )


class _Event(_Aggregate):
    action: str
    at: str


class _Search(_Aggregate):
    version: _Count
    evaluator: str
    program: _Program
    manifest: _Manifest
    trials: list[_Trial]
    confirmation: _Trial | None
    best_threshold: _Limit | None
    phase: Literal["explore", "confirm"]
    evaluated_rows: _Count
    non_improvements: _Count
    reason: str
    recorded: bool
    started_at: str | None
    deadline_at: str | None
    draft_expires_at: str
    search_end: str | None = None
    events: list[_Event]

    def check(self, status: str) -> None:
        thresholds = {Fraction(t) for t in self.program.thresholds}
        _check(
            len(thresholds) == len(self.program.thresholds) and all(0 <= t <= 1 for t in thresholds)
        )
        _check(len(self.trials) <= self.program.max_candidates <= len(thresholds))
        _check(self.manifest.explore_digest != self.manifest.confirm_digest)
        _check(len({Fraction(t.threshold) for t in self.trials}) == len(self.trials))
        _check(not self.recorded or status == "completed")
        _check(status != "draft" or not self.trials)
        best = None
        for t in self.trials:
            t.check_trial(self.manifest.explore_count, self.program, self.evaluator)
            _check(t.baseline_correct == self.trials[0].baseline_correct)
            improved = t.candidate_correct > (
                best.candidate_correct if best else t.baseline_correct
            )
            _check(t.kept == (t.verdict == "met" and improved))
            if t.kept:
                best = t
        _check(self.best_threshold == (best.threshold if best else None))
        if self.confirmation:
            self.confirmation.check_trial(self.manifest.confirm_count, self.program, self.evaluator)
            _check(status == "completed" and self.phase == "confirm")
            _check(self.confirmation.threshold == self.best_threshold)
        elif status == "completed":
            _check(best is None)
        count = sum(t.count for t in self.trials) + (
            self.confirmation.count if self.confirmation else 0
        )
        _check(count == self.evaluated_rows <= self.program.max_evaluations)


class _Outcome(_Aggregate):
    both: _Count
    win: _Count
    loss: _Count
    neither: _Count


class _Audit(_Aggregate):
    eligible: _Count
    reranked: _Count
    lexical_misses: _Count
    baseline_abstentions: _Count
    candidate_abstentions: _Count
    retrieved: _Count
    missed_shortlist: _Count
    within_shortlist_misses: _Count
    distinct_targets: _Count
    by_outcome: _Outcome
    warnings: list[str]


class _Hypothesis(_Aggregate):
    question: str
    change: str
    control: str
    falsifier: str


class _Paired(_Aggregate):
    wins: _Count
    losses: _Count
    delta_pp: float
    ci_low_pp: float
    ci_high_pp: float
    p_value: float

    def check_pairs(self, n: int, baseline: int, candidate: int) -> None:
        changed = self.wins + self.losses
        _check(0 <= baseline - self.losses == candidate - self.wins <= n - changed)
        change = 100 * (self.wins - self.losses)
        _check(math.isclose(self.delta_pp, change / n))
        _check(-100 <= self.ci_low_pp <= self.delta_pp <= self.ci_high_pp <= 100)
        # Both endpoints use the same two-sided Bonferroni recipe as the web receipts.
        low = 100 * (_cp_lower(self.wins, n) + _cp_lower(n - self.losses, n) - 1)
        high = 100 * (1 - _cp_lower(n - self.wins, n) - _cp_lower(self.losses, n))
        _check(abs(self.ci_low_pp - low) <= 1e-7 and abs(self.ci_high_pp - high) <= 1e-7)
        # Paired exact McNemar under a fair binomial null, using at most 100 pairs.
        tail = sum(math.comb(changed, i) for i in range(min(self.wins, self.losses) + 1))
        _check(math.isclose(self.p_value, min(1.0, 2 * tail / 2**changed)))


class _Ranking(_Aggregate):
    depth: int = Field(ge=5, le=10)
    top1: _Count
    top5: _Count
    topk: _Count
    any1: _Count
    any5: _Count
    anyk: _Count
    mrr: float = Field(ge=0, le=1)

    def check(self, n: int, depth: int, multiple: int) -> None:
        _check(self.depth == depth)
        _check(self.top1 <= self.top5 <= self.topk <= n)
        _check(self.any1 <= self.any5 <= self.anyk <= n)
        # Each increase needs new questions with extra labels. A question drops
        # out of the gap for good once its primary target enters the cutoff.
        previous_gap = required_labels = 0
        for primary, any_hit in (
            (self.top1, self.any1),
            (self.top5, self.any5),
            (self.topk, self.anyk),
        ):
            gap = any_hit - primary
            _check(gap >= 0)
            required_labels += max(0, gap - previous_gap)
            previous_gap = gap
        _check(required_labels <= multiple)
        if depth == 5:
            _check(self.top5 == self.topk and self.any5 == self.anyk)
        # Target ranks are private. Bound MRR using the counts at ranks 2–5 and 6–k.
        middle, late = self.top5 - self.top1, self.topk - self.top5
        low = self.top1 + middle / 5 + late / depth
        high = self.top1 + middle / 2 + late / 6
        _check(low - 1e-9 <= n * self.mrr <= high + 1e-9)
        units = n * self.mrr * math.lcm(*range(1, depth + 1))
        _check(abs(units - round(units)) <= 1e-7)


class _Paths(_Aggregate):
    lexical: _Ranking
    incumbent5: _Ranking
    incumbent: _Ranking
    hybrid: _Ranking


class _NearTies(_Aggregate):
    version: Literal["ko-bigram-v1"]
    swaps: _Count
    wins: _Count
    losses: _Count
    top1: _Count

    def check(self, n: int, path: _Ranking, audit: _Audit) -> None:
        _check(self.wins + self.losses <= self.swaps <= audit.reranked)
        _check(self.losses <= path.top1)
        _check(self.top1 == path.top1 + self.wins - self.losses)
        # Swapping the first two promotes every swapped second-place target.
        # A wrong-to-wrong swap requires a nonempty ranking with neither target.
        unchanged_wrong = self.swaps - self.wins - self.losses
        middle = path.top5 - path.top1
        available = n - path.top1 - audit.candidate_abstentions - unchanged_wrong
        max_second = min(middle, available)
        _check(self.wins <= max_second)
        # The archived MRR bounds how many of the private ranks can actually be 2.
        late = path.topk - path.top5
        low = path.top1 + self.wins / 2 + (middle - self.wins) / 5 + late / path.depth
        high = path.top1 + max_second / 2 + (middle - max_second) / 3 + late / 6
        _check(low - 1e-9 <= n * path.mrr <= high + 1e-9)


class _Discovery(_Aggregate):
    k: int = Field(ge=5, le=10)
    judged_multiple: _Count
    paths: _Paths
    paired: _Paired
    near_ties: _NearTies | None = None

    def check(self, result: _Result, audit: _Audit) -> None:
        n, paths = result.count, self.paths
        for path in (paths.lexical, paths.incumbent, paths.hybrid):
            path.check(n, self.k, self.judged_multiple)
        paths.incumbent5.check(n, 5, self.judged_multiple)
        if self.k == 5:
            _check(paths.incumbent5 == paths.incumbent)
        _check(paths.lexical.top1 == result.baseline_correct)
        _check(paths.lexical.topk + audit.lexical_misses == n)
        _check(paths.lexical.anyk + audit.baseline_abstentions <= n)
        _check(paths.hybrid.top1 == result.candidate_correct)
        _check(paths.hybrid.topk == audit.retrieved)
        _check(paths.hybrid.anyk + audit.candidate_abstentions <= n)
        _check(result.wins + result.losses <= audit.reranked)
        _check(self.paired.wins + self.paired.losses <= audit.eligible)
        self.paired.check_pairs(n, paths.incumbent5.top1, paths.hybrid.top1)
        if self.near_ties is not None:
            self.near_ties.check(n, paths.hybrid, audit)


class _Result(_Paired):
    count: int = Field(ge=2, le=100)
    baseline_correct: _Count
    candidate_correct: _Count
    both_correct: _Count
    both_wrong: _Count
    confidence_method: str
    baseline_p95_ms: float = Field(gt=0)
    candidate_p95_ms: float = Field(ge=0)
    latency_change_pct: float
    verdict: Literal["supported", "missed", "inconclusive"]
    reasons: list[str]
    hypothesis: _Hypothesis
    audit: _Audit | None = None
    discovery: _Discovery | None = None

    def check(self, program: _Retrieval) -> None:
        n = self.count
        changed = self.wins + self.losses
        _check(changed + self.both_correct + self.both_wrong == n)
        _check(self.both_correct + self.wins == self.candidate_correct)
        self.check_pairs(n, self.baseline_correct, self.candidate_correct)
        change = 100 * (self.wins - self.losses)
        ratio = (
            Fraction(str(self.candidate_p95_ms)) / Fraction(str(self.baseline_p95_ms)) - 1
        ) * 100
        _check(math.isclose(self.latency_change_pct, float(ratio)))
        goal = Fraction(program.minimum_gain)
        missed = ratio > Fraction(program.max_latency_increase) or (
            changed > 0 and change < goal * n
        )
        supported = (
            self.ci_low_pp > 0 and Fraction(str(self.ci_low_pp)) >= goal and self.p_value < 0.05
        )
        if self.audit:
            a = self.audit
            _check(a.reranked <= a.eligible <= n and a.retrieved + a.missed_shortlist == n)
            _check(a.baseline_abstentions <= n - self.baseline_correct)
            _check(a.candidate_abstentions <= n - self.candidate_correct)
            _check(0 < a.distinct_targets <= n)
            supported &= a.distinct_targets > 1 and a.reranked > 0
            _check(a.within_shortlist_misses + self.candidate_correct == a.retrieved)
            _check(a.lexical_misses <= n)
            _check(
                a.by_outcome
                == _Outcome(
                    both=self.both_correct, win=self.wins, loss=self.losses, neither=self.both_wrong
                )
            )
        expected = "missed" if missed else "supported" if supported else "inconclusive"
        _check(
            self.verdict == expected or (self.verdict == "inconclusive" and self.audit is not None)
        )


class _Retrieval(_Aggregate):
    title: str
    mode: Literal["tfidf", "minilm", "embedding", "e5", "hybrid"]
    case_review: bool = False
    top_k: _Count
    threshold: _Limit
    minimum_gain: _Limit
    max_latency_increase: _Limit
    max_seconds: _Count
    source_run_id: str | None = None


class _UsageCap(_Aggregate):
    max_tokens: _Count
    max_cost_microusd: _Count


class _Budget(_UsageCap):
    max_calls: _Count
    usd_per_million: str | None
    model: str


class _Pending(_Aggregate):
    tokens: _Count
    cost_microusd: _Count


class _Usage(_Pending):
    calls: _Count
    pending: _Pending | None
    day: str


class _Measurement(_Aggregate):
    program: _Retrieval
    model_version: str
    baseline: str
    documents: _Count
    questions: _Count
    judged_multiple: _Count | None = None
    routed: _Count
    budget: _Budget
    corpus_sha256: _Hash
    queries_sha256: _Hash
    protocol: str
    quote_id: _Hash
    approved_caps: _UsageCap
    completed_pairs: _Count
    result: _Result | None
    recorded: bool
    usage: _Usage
    reason: str
    deadline_at: str
    setup_ms: float | None = None

    def check(self, status: str) -> None:
        _check((self.result is not None) == (status == "completed"))
        _check(not self.recorded or status == "completed")
        _check(0 < self.routed <= self.questions <= 100)
        hybrid = self.program.mode == "hybrid"
        _check(hybrid == (self.protocol == "paired-top1-v3"))
        _check(hybrid == (self.judged_multiple is not None))
        if self.judged_multiple is not None:
            _check(self.judged_multiple <= self.questions)
            _check(5 <= self.program.top_k <= min(10, self.documents))
        _check(self.completed_pairs <= self.questions)
        _check(self.usage.calls <= self.budget.max_calls)
        pending = self.usage.pending or _Pending(tokens=0, cost_microusd=0)
        _check(
            self.usage.tokens + pending.tokens
            <= self.budget.max_tokens
            <= self.approved_caps.max_tokens
        )
        _check(
            self.usage.cost_microusd + pending.cost_microusd
            <= self.budget.max_cost_microusd
            <= self.approved_caps.max_cost_microusd
        )
        if self.result:
            _check(self.result.count == self.completed_pairs == self.questions)
            _check(self.usage.pending is None)
            self.result.check(self.program)
            discovery = self.result.discovery
            _check(hybrid == (discovery is not None))
            if discovery:
                _check(discovery.k == self.program.top_k)
                _check(discovery.judged_multiple == self.judged_multiple)
                if self.result.audit is None:
                    raise ValueError("missing ranking audit")
                discovery.check(self.result, self.result.audit)
            if self.result.audit:
                _check(self.result.audit.eligible == self.routed)
                _check(self.result.audit.distinct_targets <= self.documents)


def checked_summary(details: dict[str, Any], status: str, *, measured: bool) -> dict[str, Any]:
    summary = (_Measurement if measured else _Search).model_validate(details)
    summary.check(status)
    return summary.model_dump(exclude_unset=True)
