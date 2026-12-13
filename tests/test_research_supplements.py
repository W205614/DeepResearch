import json
from hashlib import sha256

import pytest

from backend.core.reliability import ServiceError, quality
from backend.domain.models import QuestionCoverage
from backend.research.coverage import claim_links, coverage_items, text_id
from backend.research.graph import ResearchGraph
from backend.research.verification_contract import VERIFICATION_CONTRACT, VERIFICATION_WIRE
from backend.services.research_supplements import merge_supplement, supplement_context


def test_original_requirements_include_the_item_omitted_by_the_plan():
    claims = [{"text": "甲提供本地部署。", "source_ids": ["W-a"]}]
    topic = "比较甲的部署条件和乙的容量。"
    model = QuestionCoverage.model_validate({"requirements": [
        {"requirement": "甲的部署", "status": "partial", "claim_indices": [0], "gap": "缺少运行条件"},
        {"requirement": "乙的容量", "status": "answered", "claim_indices": [3]},
    ]})
    rows = coverage_items(topic, ["甲的部署"], claims, model)
    assert [(row["text"], row["status"]) for row in rows] == [
        ("甲的部署", "partial"), ("乙的容量", "insufficient")]
    assert rows[0]["claim_ids"] == [text_id(claims[0]["text"])]
    assert rows[1]["claim_ids"] == []


def test_targeted_merge_updates_only_the_selected_requirement():
    old_claim = {"text": "甲支持全文索引。", "source_ids": ["W-1"], "kind": "fact"}
    new_claim = {"text": "乙支持过滤查询。", "source_ids": ["W-2"], "kind": "fact"}
    def source(key, content):
        return {"id": key, "kind": "web", "text": content, "title": key,
                "url": "https://example.com/" + key, "locator": "", "access": "fulltext"}
    old_source, new_source = source("W-1", old_claim["text"]), source("W-2", new_claim["text"])
    original = "比较甲的全文索引、乙的过滤方式和冷启动。"
    rows = coverage_items(original, [], [old_claim], QuestionCoverage.model_validate({"requirements": [
        {"requirement": "全文索引", "status": "answered", "claim_indices": [0]},
        {"requirement": "过滤", "status": "insufficient", "gap": "缺少过滤证据"},
        {"requirement": "冷启动", "status": "insufficient", "gap": "没有实测"},
    ]}))
    previous = {"requirements": rows, "claim_links": claim_links([old_claim], []), "gaps": ["没有实测"]}
    basis = {"target": rows[1], "topic": original, "claims": [{"type": "fact", **old_claim}],
             "validation": previous, "sources": [old_source]}
    current = coverage_items("过滤", [], [new_claim], QuestionCoverage.model_validate(
        {"original_request_answered": True,
         "requirements": [{"requirement": "过滤", "status": "answered", "claim_indices": [0]}]}))
    result = merge_supplement(basis, {"final_claims": [new_claim], "evidence": [new_source],
        "validation": {"requirements": current, "original_request_answered": True, "removed_claims": 0}})
    assert result["final_claims"] == [old_claim, new_claim]
    assert result["evidence"] == [old_source, new_source]
    assert result["validation"]["unanswered_questions"] == ["冷启动"]
    assert rows[1]["status"] == "insufficient"
    assert result["validation"]["supplement"]["added_source_ids"] == ["W-2"]
    assert "甲支持全文索引。" in result["report"] and "乙支持过滤查询。" in result["report"]
    assert "没有实测" in result["report"]
    assert json.loads(json.dumps(result['validation']))['source_comparisons'] == []

    other_source = source('W-3', '旧记录声称乙不支持过滤。')
    comparison = {'id': 'original-conflict', 'requirement_id': rows[1]['id'], 'question': '过滤',
        'status': 'unresolved', 'replacement': None, 'claim_ids': [], 'evidence': [
            {'source_id': old_source['id'], 'quote': old_source['text']},
            {'source_id': other_source['id'], 'quote': other_source['text']},
        ]}
    basis['sources'].append(other_source)
    basis['validation']['source_comparisons'] = [comparison]
    supplement = {'final_claims': [new_claim], 'evidence': [new_source], 'validation': {
        'requirements': current, 'original_request_answered': True, 'removed_claims': 0}}
    result = merge_supplement(basis, supplement)
    assert result['validation']['source_comparisons'] == [comparison]
    assert result['validation']['requirements'][1]['status'] == 'partial'
    assert other_source in result['evidence']


def test_resolved_analysis_gap_is_preserved_as_history_instead_of_current_coverage():
    requirement = "教程用哪个函数按表名长度排序？"
    claim = {"text": "教程用 length(tablename) 按表名长度排序。", "source_ids": ["W-tutorial"], "kind": "fact"}
    target = {"id": text_id(requirement), "text": requirement, "status": "insufficient",
              "claim_ids": [], "gap": "没有教程原文"}
    prior_gap = "初稿尚未取得教程原文，未确认示例中的函数。"
    basis = {"target": target, "topic": requirement, "claims": [], "sources": [],
             "validation": {"requirements": [target], "gaps": [prior_gap]}}
    source = {"id": "W-tutorial", "title": "教程", "locator": "", "url": "https://example.test/sort",
              "text": "Sort by length(tablename).", "access": "fulltext"}
    result = merge_supplement(basis, {"final_claims": [claim], "evidence": [source], "validation": {
        "requirements": [{**target, "status": "answered", "claim_ids": [text_id(claim["text"])], "gap": ""}],
        "removed_claims": 0,
    }})

    assert result["validation"]["gaps"] == []
    assert result["validation"]["limitations"] == [f"补查前原研究记录：{prior_gap}"]
    assert quality(result["validation"]) == "complete"
    assert basis["validation"]["gaps"] == [prior_gap]


def test_supplement_with_only_unrelated_evidence_returns_the_selected_gap():
    target = {"id": text_id("内存峰值实测是多少？"), "text": "内存峰值实测是多少？",
              "status": "partial", "claim_ids": ["original-claim"], "gap": "缺少实测记录"}
    unrelated = {"text": "笔记应用可以按标签归档。", "source_ids": ["W-notes"], "kind": "fact"}
    other = {"id": text_id("能否归档？"), "text": "能否归档？", "status": "answered",
             "gap": "", "claim_ids": [text_id(unrelated["text"])]}
    result = merge_supplement({"target": target, "validation": {"requirements": [target, other]}}, {
        "report": unrelated["text"], "validation": {"requirements": [other], "checks": [{"index": 0}]},
        "claims": [unrelated], "final_claims": [unrelated], "evidence": [{"id": "W-notes"}],
        "web_read_failures": 1,
        "web_read_reasons": ["来源正文不可访问（HTTP 404）"],
    })
    assert result["claims"] == result["final_claims"] == result["evidence"] == []
    assert result["validation"]["checks"] == result["validation"]["claim_links"] == []
    assert result["validation"]["requirements"] == [{**target, "status": "insufficient", "claim_ids": []}]
    assert result["validation"]["supplement"] == {"target_id": target["id"], "merged": False}
    assert target["gap"] in result["report"]
    assert "1 个候选网页未取得可读正文（来源正文不可访问（HTTP 404）），已排除。" in result["report"]
    assert unrelated["text"] not in result["report"]
    assert target["status"] == "partial"


async def test_inherited_document_content_must_still_match_the_base(runtime):
    document = await runtime.documents.add("alice", "example.md", b"a known condition")
    await runtime.documents.ingest(document["id"])
    current = await runtime.db.one("SELECT * FROM documents WHERE id=?", (document["id"],))
    chunk = await runtime.db.one("SELECT * FROM chunks WHERE document_id=?", (document["id"],))
    sources = json.dumps([{"id": "L-a", "kind": "local", "document_id": document["id"],
                           "chunk_id": chunk["id"], "document_hash": current["hash"],
                           "index_version": current["index_version"], "text": chunk["text"]}])
    validation = json.dumps({"verification_contract": VERIFICATION_CONTRACT, "verification_wire": VERIFICATION_WIRE,
                             "requirements": [{"id": "req-1", "status": "insufficient", "text": "运行条件是什么？"}]})
    await runtime.db.execute("""INSERT INTO runs(id,user_id,thread_id,topic,mode,status,created_at,updated_at,report,
        sources,validation,data_policy,attempt_count,created_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        ("base", "alice", "thread", "topic", "deep", "completed", "", "", "report", sources, validation, "internal", 1, ""))
    await runtime.db.execute("INSERT INTO run_artifacts VALUES(?,?,?,?,?,?,?)", ("base", "alice", 1, 0, "{}", "[]", ""))
    digest = sha256("\n".join(("report", sources, validation)).encode()).hexdigest()
    child = {"user_id": "alice", "created_by": "", "data_policy": "internal", "related_run_id": "base",
             "supplement_requirement_id": "req-1", "supplement_basis": digest, "supplement_url": None}
    context = await supplement_context(runtime.db, child)
    assert context["target"]["id"] == "req-1"
    assert context["query"] == "运行条件是什么？"
    await runtime.db.execute("UPDATE documents SET hash='new version' WHERE id=?", (document["id"],))
    with pytest.raises(ServiceError, match="引用资料已删除、变化或缺少版本记录"):
        await supplement_context(runtime.db, child)


async def test_explicit_supplement_distinguishes_new_source_from_initial_scope(runtime):
    graph = ResearchGraph(runtime.settings, runtime.db, runtime.providers, runtime.vectors, runtime.documents)
    state = {"run_id": "supplement-plan", "topic": "独立教程使用什么函数？",
             "supplement_scope": "初稿仅核对官网。教程中的函数留待补查。",
             "supplement_url": "https://example.org/tutorial", "supplement_query": "tutorial function"}
    plan = (await graph.planner(state))["plan"]
    assert plan["questions"] == [state["topic"]]
    assert plan["queries"] == [state["supplement_query"]]
    assert state["supplement_url"] in plan["scope"]
    assert state["supplement_scope"] in plan["scope"]
    assert state["supplement_scope"] == "初稿仅核对官网。教程中的函数留待补查。"


async def test_supplement_stops_on_a_changed_original_conflict_source(runtime):
    graph = ResearchGraph(runtime.settings, runtime.db, runtime.providers, runtime.vectors, runtime.documents)
    original = {'id': 'W-original', 'text': '原巡检间隔为6小时。'}
    current = {'id': original['id'], 'text': '原巡检间隔已调整为8小时。'}
    with pytest.raises(ServiceError) as error:
        await graph.judge({'supplement_sources': [original], 'web_results': [current]})
    assert error.value.code == 'source_changed'
