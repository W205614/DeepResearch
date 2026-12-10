from types import SimpleNamespace

import pytest

from backend.domain.models import ReportDraft, Verification
from backend.research.evidence_policy import validate_claim
from backend.research.graph import ResearchGraph


@pytest.mark.parametrize("claim,evidence,accepted", [
    ("资料结论仅有一条：只验证了流程。", "只验证了流程，尚未验证市场效果。", False),
    ("审计发现只有两项。", "发现凭证缺失，同时还需检查访问控制。", False),
    ("实验结果总共三项。", "观测到温度变化，压力尚未验证。", False),
    ("仅验证了流程，尚未验证市场效果。", "仅验证了流程，尚未验证市场效果。", True),
    ("发现只有两项。", "发现只有两项。", True),
    ("某一条结论仍需核查。", "某一条结论仍需核查。", True),
    ("术语“结论”与原文“验证”的对应关系尚未确认。", "仅验证了操作流程，尚未验证市场效果。", False),
    ("术语“结论”与原文“验证”的对应关系尚未确认。", "术语“结论”与原文“验证”的对应关系尚未确认。", True),
])
def test_unstated_exhaustive_counts(claim, evidence, accepted):
    assert validate_claim(claim, [{"text": evidence}])[0] is accepted


def test_explicit_count_unit_blocks_missing_unit_claim():
    sources = [
        {"text": "记录甲显示已完成人数为33名。"},
        {"text": "记录乙显示已完成人数为36名。"},
    ]
    claim = "根据所提供资料，两份记录文本中均未明确计数单位，无法判定两数单位是否等价。"

    accepted, reason = validate_claim(claim, sources)

    assert not accepted
    assert "计数单位" in reason


def test_missing_other_metadata_is_not_blocked_by_count_unit_gate():
    sources = [{"text": "记录甲显示已完成人数为33名。"}]

    accepted, _ = validate_claim("记录中未给出统计截止时间。", sources)

    assert accepted


@pytest.mark.parametrize("metric", ["单位时间完成量", "单位成本", "单位面积产出"])
def test_compound_unit_metric_is_not_a_missing_count_unit_field(metric):
    sources = [{"text": "甲方案26名参与者完成，未提供耗时与招募方式。"},
               {"text": "乙方案31名参与者完成，未提供耗时与招募方式。"}]
    claim = f"根据所提供资料，资料未提供耗时、{metric}，因此不能仅凭人数推断哪种方案效率更高。"

    accepted, _ = validate_claim(claim, sources)

    assert accepted  # Only the deterministic precheck; semantic support still requires the model.


@pytest.mark.parametrize("claim", [
    "资料未明确计数单位。", "资料未提供单位。", "资料未给出单位名称。",
    "资料没有说明单位是否一致。", "资料并未说明单位信息。",
    "资料未提供单位时间完成量，也未提供单位。",
])
def test_missing_count_unit_field_still_rejected_with_explicit_people(claim):
    accepted, reason = validate_claim(claim, [{"text": "记录显示26名参与者完成。"}])

    assert not accepted
    assert "计数单位" in reason


async def test_compound_unit_metric_still_requires_independent_semantic_verdict():
    graph = ResearchGraph.__new__(ResearchGraph)
    graph.settings = SimpleNamespace(llm_context_tokens=128000)
    seen = []

    async def ask(role, instruction, data, schema, run_id):
        seen.extend(row["index"] for row in data["claims"])
        return Verification(checks=[{"index": row["index"], "supported": False,
            "reason": "independent semantic rejection", "atomic_checks": [
                {"text": row["text"], "supported": False}]} for row in data["claims"]])

    graph.ask = ask
    draft = ReportDraft(title="metric boundary", sections=[{"heading": "fact", "claims": [{
        "text": "资料未提供耗时、单位时间完成量，因此不能仅凭人数推断效率。", "source_ids": ["s"]}]}])
    approved, checks = await graph.check_draft({"run_id": "metric-boundary"}, draft, {
        "s": {"id": "s", "text": "26名参与者完成，未提供耗时。", "access": "fulltext"}})

    assert seen == [0]
    assert not approved and not checks[0]["supported"]


def test_unstated_group_relationship_is_a_limitation_not_a_cited_claim():
    source = {"text": "检索定位试点明确记录：甲组19人全部完成；乙组21人全部未完成。没有其他结论。"}
    unsupported, reason = validate_claim(
        "根据所提供资料，资料未说明甲组与乙组之间是同一试点的不同分组、不同批次还是不同对象。",
        [source],
    )
    explicit, _ = validate_claim(
        "资料未说明甲组与乙组之间的归属关系。",
        [{"text": "资料未说明甲组与乙组之间的归属关系。"}],
    )
    assert not unsupported
    assert "主体关系" in reason
    assert explicit


@pytest.mark.parametrize("claim", [
    '根据所提供资料，两条记录均未说明完成人数所对应的统计口径、试点地区、统计时间段或'
    '"完成"的状态定义，也未明确甲方案与乙方案是否属于同一批次、同一范围或同一对象。',
    '根据所提供资料，就完成检索定位的参与者人数而言，乙方案记录为24名，多于甲方案记录的19名；'
    '但资料未说明两者的统计口径、试点地区、统计时间段与"完成"定义，也未说明是否属于同一批次、'
    '同一范围或同一对象，因此不能据此推断两方案中哪种检索效率更高。',
])
async def test_unstated_shared_scope_cannot_pass_a_permissive_validator(claim):
    graph = ResearchGraph.__new__(ResearchGraph)
    graph.settings = SimpleNamespace(llm_context_tokens=128000)
    seen = []

    async def ask(role, instruction, data, schema, run_id):
        seen.extend(c["index"] for c in data["claims"])
        return Verification(checks=[{"index": c["index"], "supported": True, "reason": "mock", "atomic_checks": [{"text": c["text"], "supported": True}]}
                                    for c in data["claims"]])

    graph.ask = ask
    draft = ReportDraft(title="数量与效率", sections=[{"heading": "结论", "claims": [
        {"text": claim, "source_ids": ["a", "b"]},
        {"text": "甲方案19名、乙方案24名参与者完成检索定位；未提供耗时，不能由人数推断效率。",
         "source_ids": ["a", "b"]},
    ]}])
    sources = {
        "a": {"id": "a", "text": "甲方案有19名参与者完成检索定位。未提供耗时与招募方式。",
              "access": "fulltext", "trust_label": "fixture"},
        "b": {"id": "b", "text": "乙方案有24名参与者完成检索定位。未提供耗时与招募方式。",
              "access": "fulltext", "trust_label": "fixture"},
    }

    approved, checks = await graph.check_draft({"run_id": "test"}, draft, sources)

    assert approved == {1}
    assert seen == [1]
    assert any(c["index"] == 0 and not c["supported"] for c in checks)


def test_explicit_missing_shared_scope_is_preserved():
    text = "资料未说明甲乙是否属于同一批次。"
    assert validate_claim(text, [{"text": text}])[0]


def test_explicit_shared_batch_blocks_reverse_uncertainty_claim():
    sources = [
        {"text": "同一批次的原始记录甲：完成引用核查的参与者为33名。尚未核对。"},
        {"text": "同一批次的原始记录乙：完成引用核查的参与者为36名。尚未核对。"},
    ]

    accepted, reason = validate_claim(
        "33名与36名之间的真值无法判定，以及两份记录是否指向同一批次也无法判定。",
        sources,
    )

    assert not accepted
    assert "同一批次" in reason


def test_shared_batch_gate_does_not_invent_a_batch_identifier():
    sources = [
        {"text": "同一批次的原始记录甲：完成引用核查的参与者为33名。"},
        {"text": "同一批次的原始记录乙：完成引用核查的参与者为36名。"},
    ]

    accepted, _ = validate_claim("两份记录均未给出具体批次编号。", sources)

    assert accepted


def test_explicit_version_supersession_blocks_unresolved_replacement_claim():
    sources = [{"text": "复核版将同一批次完成数修正为14份，并说明旧版12份已被替代。",
                "access": "fulltext", "trust_label": "fixture"}]

    unsupported, reason = validate_claim("若要判断两版数据能否替代，还需确认批次编号。", sources)
    explicit, _ = validate_claim("复核版明确说明旧版12份已被替代。", sources)

    assert not unsupported
    assert "替代" in reason
    assert explicit


def test_cited_source_id_digits_are_not_treated_as_factual_numbers():
    sources = [{
        "id": "W-53c83509b786",
        "text": "内部试点中，40名参与者完成了任务恢复。",
        "access": "fulltext",
        "trust_label": "fixture",
    }]

    accepted, _ = validate_claim(
        "根据资料W-53c83509b786，内部试点中40名参与者完成了任务恢复。",
        sources,
    )
    unsupported, reason = validate_claim(
        "根据资料W-53c83509b786，内部试点中41名参与者完成了任务恢复。",
        sources,
    )

    assert accepted
    assert not unsupported
    assert "数字" in reason


@pytest.mark.parametrize("citation", ["[W-9f55940b4021]", "(https://example.test/en/05-order-by/)"])
def test_numbered_web_citation_does_not_make_a_technical_claim_require_two_sources(citation):
    source = {
        "id": "W-9f55940b4021", "kind": "web", "access": "fulltext", "domain": "example.test",
        "url": "https://example.test/en/05-order-by/", "title": "ORDER BY tutorial",
        "text": "The example sorts by length(tablename) and then returns 20 rows.",
    }

    assert validate_claim(f"The example sorts by length(tablename). {citation}", [source])[0]
    accepted, reason = validate_claim(f"The example returns 20 rows. {citation}", [source])
    assert not accepted and "两个独立网页域名" in reason
    accepted, reason = validate_claim(f"The example returns 21 rows. {citation}", [source])
    assert not accepted and "数字" in reason


@pytest.mark.parametrize("current,modified,expected", [
    ("860元人民币", "860元人民币", True),
    ("860元人民币", "860 RMB", True),
    ("860元人民币", "861元人民币", False),
    ("860元人民币", "860美元", False),
    ("字符1–139", "字符1–149", False),
    ("《orbit-policy.pdf》", "《other.pdf》", False),
])
def test_followup_accepts_cited_pdf_locator_and_cny_aliases(current, modified, expected):
    source = {
        "id": "L-c097f8ac94fe", "kind": "local", "title": "orbit-policy.pdf", "locator": "第 1 页 · 字符 1–139",
        "text": "DAILY-ORBIT audit fixture. Full-time employees: Travel reimbursement cap is 860 CNY per trip. "
                "Interns are excluded. Reviewed on 2026-12-10.",
    }
    claim = (
        "根据所提供的本地《orbit-policy.pdf》，实习生不能使用该单次差旅报销额度。"
        "第1页（所提供定位：字符1–139）原文为：“Full-time employees: Travel reimbursement cap is 860 CNY per trip. "
        "Interns are excluded.” 即全职员工的差旅报销上限为每次860元人民币，实习生被明确排除。"
    )
    accepted, reason = validate_claim(claim.replace(current, modified), [source])
    assert accepted == expected, reason


@pytest.mark.parametrize("prefix,title,locator,expected", [
    ("本地资料", "orbit-policy.pdf", "第1页", True),
    ("本地 DAILY-ORBIT 资料", "orbit-policy.pdf", "（第1页）", True),
    ("本地 DAILY-ORBIT 资料", "orbit-policy.pdf", "(第 1 页)", True),
    ("本地资料", "orbit-policy.pdf", "第2页", False),
    ("本地资料", "orbit-policy.pdf", "（第860页）", False),
    ("本地资料", "different.pdf", "第1页", False),
])
def test_local_pdf_scope_only_ignores_the_cited_page(prefix, title, locator, expected):
    source = {
        "kind": "local", "title": "orbit-policy.pdf", "locator": "第 1 页 · 字符 1–139",
        "text": "Full-time employees: Travel reimbursement cap is 860 CNY per trip. Interns are excluded.",
    }
    claim = f"根据所提供的{prefix}《{title}》{locator}，正式员工单次差旅报销上限为人民币860元。"
    accepted, reason = validate_claim(claim, [source])
    assert accepted == expected, reason


def test_unbound_variant_of_cited_url_cannot_hide_an_unsupported_number():
    source = {"kind": "web", "access": "fulltext", "domain": "example.test",
              "url": "https://example.test/en/05-order-by/", "text": "Sort by length(tablename)."}
    accepted, reason = validate_claim(
        "Sort by length(tablename) (https://example.test/en/05-order-by/?version=99).", [source])
    assert not accepted and "数字" in reason


@pytest.mark.asyncio
async def test_permissive_model_cannot_approve_exhaustive_scope():
    graph = ResearchGraph.__new__(ResearchGraph)
    graph.settings = SimpleNamespace(llm_context_tokens=128000)
    seen = []

    async def ask(role, instruction, data, schema, run_id):
        seen.extend(c["index"] for c in data["claims"])
        return Verification(checks=[{"index": c["index"], "supported": True, "reason": "mock", "atomic_checks": [{"text": c["text"], "supported": True}]}
                                    for c in data["claims"]])

    graph.ask = ask
    draft = ReportDraft(title="范围回归", sections=[{"heading": "发现", "claims": [
        {"text": "结论仅有一条：只验证了流程。", "source_ids": ["s"]},
        {"text": "只验证了流程，尚未验证市场效果。", "source_ids": ["s"]},
    ]}])
    approved, checks = await graph.check_draft({"run_id": "test"}, draft,
        {"s": {"id": "s", "text": "只验证了流程，尚未验证市场效果。", "access": "fulltext"}})
    assert approved == {1}
    assert seen == [1]
    assert any(c["index"] == 0 and not c["supported"] for c in checks)


@pytest.mark.asyncio
async def test_permissive_model_cannot_approve_missing_unit_claim():
    graph = ResearchGraph.__new__(ResearchGraph)
    graph.settings = SimpleNamespace(llm_context_tokens=128000)
    seen = []

    async def ask(role, instruction, data, schema, run_id):
        seen.extend(c["index"] for c in data["claims"])
        return Verification(checks=[{"index": c["index"], "supported": True, "reason": "mock", "atomic_checks": [{"text": c["text"], "supported": True}]}
                                    for c in data["claims"]])

    graph.ask = ask
    draft = ReportDraft(title="计数单位回归", sections=[{"heading": "发现", "claims": [
        {"text": "两份记录均未明确计数单位。", "source_ids": ["a", "b"]},
        {"text": "记录甲为33名，记录乙为36名。", "source_ids": ["a", "b"]},
    ]}])
    sources = {
        "a": {"id": "a", "text": "记录甲为33名。", "access": "fulltext", "trust_label": "fixture"},
        "b": {"id": "b", "text": "记录乙为36名。", "access": "fulltext", "trust_label": "fixture"},
    }

    approved, checks = await graph.check_draft({"run_id": "test"}, draft, sources)

    assert approved == {1}
    assert seen == [1]
    assert any(c["index"] == 0 and not c["supported"] for c in checks)
