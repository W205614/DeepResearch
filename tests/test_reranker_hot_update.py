import asyncio
import json

import httpx
import pytest

import backend.services.documents as documents_module
from backend.core.clamav import ScanRejected
from backend.infrastructure.providers import ServiceError
from backend.core.usage_governance import paid_scope


@pytest.fixture(autouse=True)
def explicit_mock_accounting_identity():
    # These adapters use MockTransport; pure demo model/embedding calls stay local.
    with paid_scope("alice", "reranker-fixture", "evaluation"):
        yield


async def add_ready(runtime, name: str, text: str):
    document = await runtime.documents.add("alice", name, text.encode())
    await runtime.documents.ingest(document["id"])
    return await runtime.db.one("SELECT * FROM documents WHERE id=?", (document["id"],))


async def test_openai_reranker_reuses_llm_credentials_and_tracks_usage(runtime):
    from pydantic import SecretStr

    runtime.settings.reranker_enabled = True
    runtime.settings.reranker_provider = "openai"
    runtime.settings.reranker_model = "gpt-6-luna"
    runtime.settings.llm_api_key = SecretStr("gpt-test")
    runtime.settings.reranker_api_key = SecretStr("separate-http-secret")
    runtime.settings.reranker_url = "https://reranker.test/rerank"
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": '{"ranking":[1,2]}'}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 15}})

    await runtime.providers.client.aclose()
    runtime.providers.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    rows = [{"text": "first"}, {"text": "second", "ranking_text": "title: second"}, {"text": "third"}]
    assert await runtime.reranker.rerank("question", rows, 2) == [(1, 1.0), (2, 0.5)]
    request, = requests
    assert str(request.url) == "https://api.openai.com/v1/chat/completions"
    assert request.headers["Authorization"] == "Bearer gpt-test"
    payload = json.loads(request.content)
    assert payload["model"] == "gpt-6-luna" and payload["store"] is False
    assert json.loads(payload["messages"][1]["content"]) == {
        "query": "question", "passages": {"0": "first", "1": "title: second", "2": "third"}}
    usage = await runtime.db.one("SELECT * FROM usage_attempts WHERE kind='reranker'")
    assert usage["settled"] and (usage["actual_input"], usage["actual_output"]) == (100, 15)
    contract = runtime.reranker.contract_key
    runtime.settings.reranker_provider = "http"
    assert contract != runtime.reranker.contract_key


def test_openai_order_rejects_duplicate_indices():
    from backend.infrastructure.reranker import openai_order

    body = {"choices": [{"message": {"content": '{"ranking":[1,1]}'}, "finish_reason": "stop"}]}
    with pytest.raises(ValueError, match="invalid passage ranking"):
        openai_order(body, 3, 2)


@pytest.mark.parametrize("ranking", [[], [True], [110], [-1], [1, 2], ["90"]])
async def test_bad_gpt_ranking_never_cached(runtime, ranking):
    from pydantic import SecretStr

    await add_ready(runtime, "one.md", "ALPHA first evidence")
    runtime.settings.reranker_enabled = True
    runtime.settings.reranker_provider = "openai"
    runtime.settings.reranker_model = "gpt-6-luna"
    runtime.settings.llm_api_key = SecretStr("gpt-test")
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"choices": [
            {"message": {"content": json.dumps({"ranking": ranking})}, "finish_reason": "stop"}]})

    await runtime.providers.client.aclose()
    runtime.providers.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    for _ in range(2):
        hits = await runtime.documents.search("alice", ["ALPHA"])
        assert hits[0]["ranking_stage"] == "fusion_fallback"
    assert len(calls) == 2


async def test_reranker_uses_original_query_and_cache_contract(runtime):
    await add_ready(runtime, "one.md", "ALPHA first evidence")
    await add_ready(runtime, "two.md", "ALPHA second evidence")
    runtime.settings.reranker_enabled = True
    runtime.settings.reranker_url = "https://reranker.test/rerank"
    runtime.settings.reranker_model = "fixture-v1"
    calls = []

    async def handler(request):
        body = json.loads(request.content)
        calls.append(body)
        count = min(body["top_n"], len(body["documents"]))
        return httpx.Response(200, json={"results": [
            {"index": index, "relevance_score": 0.9 - position * 0.1}
            for position, index in enumerate(reversed(range(len(body["documents"]))))
        ][:count]})

    await runtime.reranker.client.aclose()
    runtime.reranker.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    rewritten = ["ALPHA rewritten", "second retrieval expansion"]
    first = await runtime.documents.search("alice", rewritten, limit=2, rerank_query="ALPHA original")
    second = await runtime.documents.search("alice", rewritten, limit=2, rerank_query="ALPHA original")

    assert first == second
    assert len(calls) == 1 and calls[0]["query"] == "ALPHA original"
    assert all(row["ranking_stage"] == "rerank" and row["rerank_score"] is not None for row in first)

    runtime.settings.reranker_model = "fixture-v2"
    await runtime.documents.search("alice", rewritten, limit=2, rerank_query="ALPHA original")
    assert len(calls) == 2

    runtime.settings.reranker_candidate_limit += 1
    await runtime.documents.search("alice", rewritten, limit=2, rerank_query="ALPHA original")
    assert len(calls) == 3

    await runtime.documents.search("alice", rewritten, limit=2, rerank_query="ALPHA changed original")
    assert len(calls) == 4


async def test_reranker_supports_string_document_provider_contract(runtime):
    await add_ready(runtime, "strings.md", "ALPHA string document evidence")
    runtime.settings.reranker_enabled = True
    runtime.settings.reranker_url = "https://reranker.test/rerank"
    runtime.settings.reranker_model = "fixture-v1"
    runtime.settings.reranker_document_format = "strings"
    payloads = []

    async def handler(request):
        body = json.loads(request.content)
        payloads.append(body)
        return httpx.Response(200, json={"results": [{"index": 0, "relevance_score": 0.9}]})

    await runtime.reranker.client.aclose()
    runtime.reranker.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    result = await runtime.documents.search("alice", ["ALPHA"], limit=1, rerank_query="original ALPHA")

    assert result[0]["ranking_stage"] == "rerank"
    assert len(payloads[0]["documents"]) == 1
    assert "标题：strings.md" in payloads[0]["documents"][0]
    assert payloads[0]["documents"][0].endswith("原文：ALPHA string document evidence")
    assert result[0]["text"] == "ALPHA string document evidence"


@pytest.mark.parametrize("response", [
    httpx.Response(503),
    httpx.Response(401),
    httpx.Response(200, json={"results": [{"index": 999, "relevance_score": 1.0}]}),
    httpx.Response(200, json={"results": [
        {"index": 0, "relevance_score": 1.0}, {"index": 0, "relevance_score": 0.5}]}),
    httpx.Response(200, json={"results": [{"index": 0, "relevance_score": "high"}]}),
])
async def test_reranker_failure_falls_back_and_is_not_cached(runtime, response):
    await add_ready(runtime, "fallback.md", "ALPHA fallback evidence")
    runtime.settings.reranker_enabled = True
    runtime.settings.reranker_url = "https://reranker.test/rerank"
    runtime.settings.reranker_model = "fixture-v1"
    calls = 0

    async def handler(_request):
        nonlocal calls
        calls += 1
        return response

    await runtime.reranker.client.aclose()
    runtime.reranker.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    first = await runtime.documents.search("alice", ["ALPHA"], limit=1)
    second = await runtime.documents.search("alice", ["ALPHA"], limit=1)

    assert first == second and first.reasons == ["reranker_unavailable"]
    assert first[0]["ranking_stage"] == "fusion_fallback" and calls == 2
    assert not await runtime.db.one("SELECT result FROM document_search_cache WHERE user_id='alice'")


async def test_reranker_timeout_and_policy_block_are_fallbacks(runtime):
    await add_ready(runtime, "timeout.md", "ALPHA timeout evidence")
    runtime.settings.reranker_enabled = True
    runtime.settings.reranker_url = "https://reranker.test/rerank"
    runtime.settings.reranker_model = "fixture-v1"
    runtime.settings.reranker_timeout_seconds = 0.1
    calls = 0

    async def slow(_request):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.2)
        return httpx.Response(200, json={"results": [{"index": 0, "relevance_score": 1.0}]})

    await runtime.reranker.client.aclose()
    runtime.reranker.client = httpx.AsyncClient(transport=httpx.MockTransport(slow))
    timed_out = await runtime.documents.search("alice", ["ALPHA"], limit=1)
    assert calls == 1 and timed_out.reasons == ["reranker_unavailable"]

    runtime.settings.demo_mode = False
    runtime.settings.allow_internal_model_processing = False
    blocked = await runtime.documents.search("alice", ["ALPHA policy"], limit=1)
    assert calls == 1 and blocked.reasons == ["policy_blocked", "reranker_unavailable"]
    assert blocked[0]["ranking_stage"] == "fusion_fallback"


async def test_hot_update_switches_version_and_archives_old_object(runtime):
    document = await add_ready(runtime, "guide.md", "OLD_ONLY original evidence")
    old_key, old_version = document["object_key"], document["index_version"]

    replacement = await runtime.documents.replace(document["id"], "alice", "guide-v2.md", b"NEW_ONLY replacement evidence")
    assert replacement["status"] == "rebuilding" and replacement["pending_version"] == old_version + 1
    assert await runtime.documents.store.exists("uploads", old_key)
    await runtime.documents.ingest(document["id"])

    current = await runtime.db.one("SELECT * FROM documents WHERE id=?", (document["id"],))
    chunks = await runtime.db.rows("SELECT text FROM chunks WHERE document_id=?", (document["id"],))
    assert current["status"] == "ready" and current["index_version"] == old_version + 1
    assert current["name"] == "guide-v2.md" and current["pending_version"] == 0
    assert "NEW_ONLY" in " ".join(row["text"] for row in chunks)
    assert await runtime.documents.store.exists("uploads", old_key)
    assert await runtime.db.one("SELECT version FROM document_versions WHERE document_id=? AND version=?", (document["id"], old_version))


async def test_hot_update_failure_keeps_old_version(runtime, monkeypatch):
    document = await add_ready(runtime, "stable.md", "STABLE_OLD evidence")
    old_key, old_version = document["object_key"], document["index_version"]
    replacement = await runtime.documents.replace(document["id"], "alice", "broken.md", b"BROKEN_NEW evidence")
    pending_key = replacement["pending_object_key"]

    async def failed_embed(_texts):
        raise ServiceError("fixture embedding failure")

    monkeypatch.setattr(runtime.providers, "embed", failed_embed)
    with pytest.raises(ServiceError, match="fixture embedding failure"):
        await runtime.documents.ingest(document["id"])

    current = await runtime.db.one("SELECT * FROM documents WHERE id=?", (document["id"],))
    chunks = await runtime.db.rows("SELECT text FROM chunks WHERE document_id=?", (document["id"],))
    assert current["status"] == "ready" and current["index_version"] == old_version
    assert current["object_key"] == old_key and current["pending_version"] == 0
    assert "STABLE_OLD" in " ".join(row["text"] for row in chunks)
    assert await runtime.documents.store.exists("uploads", old_key)
    assert not await runtime.documents.store.exists("uploads", pending_key)


async def test_hot_update_rejects_unchanged_duplicate_and_delete_wins(runtime):
    first = await add_ready(runtime, "first.md", "FIRST unique evidence")
    await add_ready(runtime, "second.md", "SECOND duplicate target")

    with pytest.raises(ServiceError) as unchanged:
        await runtime.documents.replace(first["id"], "alice", "first.md", b"FIRST unique evidence")
    assert unchanged.value.code == "document_unchanged"
    with pytest.raises(ServiceError) as duplicate:
        await runtime.documents.replace(first["id"], "alice", "duplicate.md", b"SECOND duplicate target")
    assert duplicate.value.code == "document_duplicate"

    replacement = await runtime.documents.replace(first["id"], "alice", "third.md", b"THIRD pending evidence")
    pending_key = replacement["pending_object_key"]
    await runtime.documents.delete(first["id"], "alice")
    await runtime.documents.ingest(first["id"])
    current = await runtime.db.one("SELECT status FROM documents WHERE id=?", (first["id"],))
    assert current["status"] == "deleted"
    assert not await runtime.documents.store.exists("uploads", pending_key)


async def test_pending_version_is_protected_from_cleanup(runtime):
    document = await add_ready(runtime, "protected.md", "PROTECTED old evidence")
    replacement = await runtime.documents.replace(document["id"], "alice", "protected-v2.md", b"PROTECTED new evidence")
    await runtime.db.execute("""INSERT OR IGNORE INTO document_cleanup(document_id,user_id,version,object_key)
        VALUES(?,?,?,?)""", (document["id"], "alice", replacement["pending_version"], replacement["pending_object_key"]))
    await runtime.documents.cleanup_pending()
    assert await runtime.documents.store.exists("uploads", replacement["pending_object_key"])
    assert await runtime.db.one("SELECT version FROM document_cleanup WHERE document_id=? AND version=?",
                                (document["id"], replacement["pending_version"]))


async def test_replacement_scan_failure_keeps_ready_version_and_records_error(runtime, monkeypatch):
    document = await add_ready(runtime, "safe.md", "SAFE current evidence")

    async def reject(_settings, _content):
        raise ScanRejected("fixture replacement rejected")

    monkeypatch.setattr(documents_module, "scan", reject)
    with pytest.raises(ScanRejected):
        await runtime.documents.replace(document["id"], "alice", "unsafe.md", b"UNSAFE replacement evidence")
    current = await runtime.db.one("SELECT * FROM documents WHERE id=?", (document["id"],))
    assert current["status"] == "ready" and current["index_version"] == document["index_version"]
    assert current["error"] == "fixture replacement rejected"
    assert await runtime.documents.store.exists("uploads", document["object_key"])


async def test_concurrent_replacements_cannot_delete_winning_stage(runtime, monkeypatch):
    document = await add_ready(runtime, "race.md", "RACE current evidence")
    entered, release = asyncio.Event(), asyncio.Event()

    async def paused_scan(_settings, _content):
        entered.set()
        await release.wait()

    monkeypatch.setattr(documents_module, "scan", paused_scan)
    first = asyncio.create_task(runtime.documents.replace(
        document["id"], "alice", "race-v2.md", b"RACE winning replacement"))
    await entered.wait()
    second = asyncio.create_task(runtime.documents.replace(
        document["id"], "alice", "race-v3.md", b"RACE losing replacement"))
    await asyncio.sleep(0)
    release.set()
    winner = await first
    with pytest.raises(ServiceError) as busy:
        await second
    assert busy.value.code == "document_busy"
    assert await runtime.documents.store.exists("uploads", winner["pending_object_key"])


async def test_metadata_ranking_disambiguates_identical_clauses_without_rewriting_evidence(runtime,monkeypatch):
    first=await add_ready(runtime,"alpha.md","正式员工报销须提交凭证。\n")
    second=await add_ready(runtime,"beta.md","正式员工报销须提交凭证。\n\n")
    chunks=await runtime.db.rows("SELECT id,document_id,text FROM chunks ORDER BY id")
    async def tied_vectors(*args,limit,**kwargs):
        return [{"id":row["id"],"score":0.8} for row in chunks][:limit]
    monkeypatch.setattr(runtime.vectors,"search",tied_vectors)
    rows=await runtime.documents.search("alice",["beta 报销 提交凭证"],limit=1)
    assert rows[0]["document_id"] == second["id"]
    assert rows[0]["text"] == "正式员工报销须提交凭证。"
    assert "定位：正文" in rows[0]["ranking_text"] and "beta.md" in rows[0]["ranking_text"]
    assert rows[0]["document_id"] != first["id"]
    payloads=[]
    async def rerank(request):
        payload=json.loads(request.content)
        payloads.append(payload)
        documents=payload["documents"]
        index=next(i for i,row in enumerate(documents) if "标题：beta.md" in row["text"])
        return httpx.Response(200,json={"results":[{"index":index,"relevance_score":0.99}]})
    runtime.settings.reranker_enabled=True
    runtime.settings.reranker_url="https://reranker.test/rerank"
    runtime.settings.reranker_model="metadata-fixture"
    await runtime.reranker.client.aclose()
    runtime.reranker.client=httpx.AsyncClient(transport=httpx.MockTransport(rerank))
    rows=await runtime.documents.search("alice",["beta 报销 提交凭证"],limit=1)
    assert rows[0]["document_id"]==second["id"] and payloads
    assert rows[0]["text"]=="正式员工报销须提交凭证。"
