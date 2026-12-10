import json
import csv
from argparse import Namespace

import httpx
import pytest

from backend.core.reliability import ServiceError
from scripts.closeout_ledger import CloseoutLedger, SCOPE
from scripts.closeout_live_checks import citation_checks, supplement_names_function
from scripts import evaluate_closeout
from scripts.evaluate_closeout import attempt, manifest, pair_specs, supported_facts
from scripts.closeout_summary import comparison_decision
from scripts import pilot_evidence


@pytest.mark.asyncio
async def test_closeout_transport_accounts_for_actual_unknown_and_blocked_requests(tmp_path, monkeypatch):
    from scripts import closeout_ledger

    monkeypatch.setitem(closeout_ledger.LIMITS, "http", 2)
    ledger = CloseoutLedger(tmp_path / "paid.sqlite")
    cases_seen = []

    def handle(request):
        cases_seen.append(json.loads(request.content)["model"])
        if len(cases_seen) == 1:
            return httpx.Response(200, json={"usage": {"prompt_tokens": 500, "completion_tokens": 50,
                                                       "prompt_tokens_details": {"cached_tokens": 100}}})
        return httpx.Response(503, json={"error": "missing usage"})

    async def post(client, model):
        return await client.post("https://api.openai.com/v1/chat/completions",
                                 headers={"Authorization": "Bearer placeholder"},
                                 json={"model": model, "max_completion_tokens": 500})

    with ledger.transport(), pytest.raises(ServiceError, match="budget exhausted"):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            token = SCOPE.set("case/baseline/")
            try:
                assert (await post(client, "gpt-6.1-sol")).status_code == 200
            finally:
                SCOPE.reset(token)
            token = SCOPE.set("case/candidate/")
            try:
                assert (await post(client, "gpt-6.2-sol")).status_code == 503
                await post(client, "gpt-6.2-sol")
            finally:
                SCOPE.reset(token)
    assert cases_seen == ["gpt-6.1-sol", "gpt-6.2-sol"]
    baseline = ledger.totals("case/baseline/")
    assert baseline["input_tokens"] == 500
    assert baseline["known_estimated_usd"] == .00131
    assert baseline["unknown_amount_requests"] == 0
    candidate = ledger.totals("case/candidate/")
    assert candidate["http"] == 1 and candidate["unknown_amount_requests"] == 1
    assert candidate["unknown_reserved_usd"] > 0


def test_dollar_cap_reserves_hosted_search_and_ignores_unsupported_inputs(tmp_path, monkeypatch):
    from scripts import closeout_ledger

    monkeypatch.setitem(closeout_ledger.LIMITS, "microdollars", 5_500_000)
    ledger = CloseoutLedger(tmp_path / "paid.sqlite")
    search = {"model": "gpt-6.2-sol", "max_output_tokens": 1800, "max_tool_calls": 1}
    attempt_id = ledger.reserve("search/", "search", search)
    with pytest.raises(ServiceError, match="budget exhausted"):
        ledger.reserve("search/", "search", search)
    ledger.settle(attempt_id, 200, {"usage": {"input_tokens": 120, "output_tokens": 20},
                                    "output": [{"type": "web_search_call"}, {"type": "message"}]})
    assert ledger.totals()["search_calls"] == 1
    assert ledger.totals()["known_estimated_usd"] == .01044
    assert ledger.reserve("search/", "search", search) != attempt_id


@pytest.mark.asyncio
async def test_saved_failures_remain_visible_and_generation_does_not_repeat(tmp_path):
    ledger = CloseoutLedger(tmp_path / "paid.sqlite")
    path = tmp_path / "failed.json"

    async def operation():
        raise ServiceError("failure", code="context_too_large")

    first = await attempt(path, ledger, "pair/generate/baseline/1/x/", operation)

    async def unexpected_call():
        pytest.fail("A recorded attempt must not call the model again")

    assert first == await attempt(path, ledger, "pair/generate/baseline/1/x/", unexpected_call)
    assert not first["passed"] and first["error_code"] == "context_too_large"


def test_pair_manifest_has_fixed_case_counts_and_deduplicates_supported_facts():
    frozen = manifest()
    assert len(frozen["cases"]) == 10
    assert len(list(pair_specs(frozen["cases"]))) == 16
    assert supported_facts("事实 A [W-a]\n事实   A [W-b]\n另一结论 [W-c]\n- [W-d] 资料", [
        {"index": 0, "supported": True}, {"index": 1, "supported": True}, {"index": 2, "supported": False},
    ]) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(("live", "host"), [(False, "fixtures.example.org"), (True, "www.postgresql.org")])
async def test_fixed_and_live_generation_use_their_own_trusted_origin(tmp_path, monkeypatch, live, host):
    class InspectSettings:
        def __init__(self, settings, *, isolated_mode):
            assert isolated_mode and not settings.database_url and settings.trusted_source_label(host)
            assert not settings.trusted_source_label("pgexp.pgsql.cc")

        async def start(self):
            raise LookupError("checked effective config")

    monkeypatch.setattr(evaluate_closeout, "Runtime", InspectSettings)
    with pytest.raises(LookupError, match="checked effective config"):
        await evaluate_closeout.generate({}, tmp_path, live=live)


def test_live_citations_count_verified_claims_instead_of_mentions_in_headings():
    result = {"status": "completed", "report": "# Is ASC the default?", "sources": [
        {"id": "W-a", "url": "https://www.postgresql.org/docs/17/queries-order.html", "access": "fulltext"},
        {"id": "W-b", "url": "https://www.pgtutorial.com/postgresql-tutorial/postgresql-order-by/", "access": "fulltext"},
    ], "validation": {"original_request_answered": True, "quality": "partial", "unanswered_questions": [],
                      "checks": [{"claim_id": "claim", "supported": True, "verification_complete": True}],
                      "claim_links": [{"id": "claim", "text": "ASC is the default", "source_ids": ["W-a"]}]}}
    assert citation_checks("official", result)["passed"]
    assert not citation_checks("cross-source", result)["passed"]
    result["validation"]["claim_links"][0]["source_ids"].append("W-b")
    assert citation_checks("cross-source", result)["passed"]
    assert not citation_checks("official", result)["passed"]


def test_supplement_uses_verified_target_claim_before_markdown_escaping():
    saved = {"requirements": [{"id": "req", "status": "answered", "claim_ids": ["c"]}],
             "checks": [{"claim_id": "c", "supported": True, "verification_complete": True}],
             "claim_links": [{"id": "c", "text": "按表名 length (tablename) 排序。", "source_ids": ["W-1"]}]}
    assert supplement_names_function(saved, "req", {"W-1"})
    assert not supplement_names_function(saved, "req", {"W-2"})
    saved["checks"][0]["supported"] = False
    assert not supplement_names_function(saved, "req", {"W-1"})


def test_paired_model_review_blinds_models_and_accepts_only_complete_ratings(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    root = tmp_path / ".cache"
    root.mkdir()
    source = root / "source.md"
    source.write_text("frozen source", encoding="utf-8")
    tasks, submissions = root / "tasks.json", root / "submissions.json"
    pilot_evidence.write_json(tasks, {"comparison": "models", "tasks": [
        {"id": "case", "question": "question", "success_criteria": "criteria", "source_files": [str(source)]}]})
    rows = []
    for arm in ("baseline", "candidate"):
        report = root / f"{arm}.md"
        report.write_text("anonymous report", encoding="utf-8")
        rows.append({"task_id": "case", "arm": arm, "file": str(report), "elapsed_seconds": 1})
    pilot_evidence.write_json(submissions, {"submissions": rows})
    args = Namespace(tasks=tasks, submissions=submissions, review_dir=root / "blind", private_dir=root / "key",
                     output=root / "result.json")
    pilot_evidence.prepare(args)
    sheet = args.review_dir / "review.csv"
    assert "candidate" not in sheet.read_text(encoding="utf-8-sig")
    with pytest.raises(ValueError, match="missing reviewer_id"):
        pilot_evidence.summarize(args)
    with sheet.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields, ratings = reader.fieldnames, list(reader)
    for rating in ratings:
        rating.update(reviewer_id="r1", usable_claims="1", factual_errors="0", missing_requirements="0",
                      edit_count="0", accepted="1", serious_factual_errors="0", insight="2", readability="2")
    with sheet.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(ratings)
    assert pilot_evidence.summarize(args)["paired_mean_deltas"]["candidate_minus_baseline_accepted"] == 0
    for rating in ratings:
        rating["reviewer_id"] = "codex"
    with sheet.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(ratings)
    with pytest.raises(ValueError, match="exported separately"):
        pilot_evidence.summarize(args)
    args.reviewer_kind = "codex"
    pilot_evidence.summarize(args)
    assert json.loads(args.output.read_bytes())["reviewer_kind"] == "codex"


def test_candidate_selection_requires_quality_cost_and_human_evidence():
    baseline = {"primary_graded": 10, "passed": 9, "mean_coverage": .90, "median_seconds": 10,
                "critical_or_repeat_failures": [], "estimated_usd_per_passing_report": 1}
    candidate = {**baseline, "passed": 10, "estimated_usd_per_passing_report": 1.05}
    comparison = {"arms": {"baseline": baseline, "candidate": candidate},
                  "pairs": [{"baseline": {"passed": True}, "candidate": {"passed": True}}] * 16}
    assert comparison_decision(comparison)[0] == "candidate"
    human = {"task_results": {"case": {"candidate": {"serious_factual_errors": 1},
                                      "baseline": {"serious_factual_errors": 0}}}}
    assert comparison_decision(comparison, human)[0] == "baseline"
    candidate["estimated_usd_per_passing_report"] = None
    baseline["generation_usage"] = {"known_estimated_usd": 1, "unknown_reserved_usd": 0}
    candidate["generation_usage"] = {"known_estimated_usd": 1, "unknown_reserved_usd": .2}
    assert comparison_decision(comparison)[0] == "baseline"
