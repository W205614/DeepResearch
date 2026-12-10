"""Summarize frozen closeout artifacts and apply the agreed selection gates offline."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.evaluate_closeout import ARMS, read, write  # noqa: E402
from scripts.pilot_evidence import require_local_dir  # noqa: E402


GATES = ("answers", "research", "stability", "extensions")
LIVE = ("official", "cross-source", "supplement")


def comparison_decision(comparison, review=None):
    old, new = (comparison["arms"][arm] for arm in ARMS)
    expected = comparison["pairs"]
    if (len(expected) != 16 or any(any(arm not in pair for arm in ARMS) for pair in expected)
            or any(arm["primary_graded"] != 10 for arm in (old, new))):
        return "pending", ["同题或重复结果不齐"]
    coverage_delta = new["mean_coverage"] - old["mean_coverage"]
    old_cost, new_cost = (arm["estimated_usd_per_passing_report"] for arm in (old, new))
    # Compare the conservative candidate cost against the baseline's known charges.
    # The raw estimate stays unknown where usage is incomplete.
    if old_cost is None or new_cost is None:
        costs = {}
        for arm, scores in (("baseline", old), ("candidate", new)):
            passing = sum(pair[arm]["passed"] is True for pair in expected)
            usage = scores["generation_usage"]
            total = usage["known_estimated_usd"] + (usage["unknown_reserved_usd"] if arm == "candidate" else 0)
            costs[arm] = total / passing if passing else None
        old_cost, new_cost = costs.values()
    reasons = []
    if new["critical_or_repeat_failures"]:
        reasons.append("候选模型存在关键题或重复运行失败")
    if new["passed"] < old["passed"] or coverage_delta < -1e-9:
        reasons.append("候选模型的通过数或平均事实覆盖下降")
    if new_cost is None or not old_cost or new_cost > old_cost * 1.10 + 1e-9:
        reasons.append("未证实候选模型每份合格报告费用的增幅在 10% 以内")
    if new["median_seconds"] > old["median_seconds"] * 1.20:
        reasons.append("候选模型生成耗时中位数增幅超过 20%")
    if review and any(arms["candidate"]["serious_factual_errors"] > arms["baseline"]["serious_factual_errors"]
                      for arms in review["task_results"].values()):
        reasons.append("候选模型在匿名复核中新增严重事实或引用错误")
    if (new["passed"] <= old["passed"] and coverage_delta < .05 - 1e-9
            and (not old_cost or new_cost is None or new_cost > old_cost * .90 + 1e-9)):
        reasons.append("候选模型未达到约定的质量提升或降本幅度")
    return ("baseline", reasons) if reasons else ("candidate", [])


def artifact_status(path):
    if not path.exists():
        return "待验收"
    row = read(path)
    passed = row.get("passed", row.get("summary", {}).get("passed"))
    return "通过" if passed is True else "失败"


def export_pair_telemetry(root, comparison):
    timings_by_run = {}
    for db_path in (root / "state").glob("*/research.sqlite3"):
        with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
            if not connection.execute("SELECT 1 FROM sqlite_master WHERE name='events'").fetchone():
                continue
            for run_id, raw in connection.execute("SELECT run_id,data FROM events WHERE type='node_end' ORDER BY rowid"):
                event = json.loads(raw)
                timings = timings_by_run.setdefault(run_id, {})
                timings.setdefault(event["node"], []).append(event["duration_ms"])
    rows = comparison["pairs"]
    for row in rows:
        for arm in ARMS:
            if arm in row:
                generated = read(row[arm]["generation"])
                row[arm]["node_run_times_ms"] = timings_by_run.get(generated.get("run_id"), {})
        if all(arm in row for arm in ARMS):
            old, new = (row[arm]["generation_usage"] for arm in ARMS)
            row["delta"].update({f"generation_{key}": new[key] - old[key] for key in
                                 ("http", "input_tokens", "output_tokens", "unknown_amount_requests")})
            row["delta"]["generation_estimated_usd"] = (new["known_estimated_usd"] - old["known_estimated_usd"]
                                                         if not (old["unknown_amount_requests"] or
                                                                 new["unknown_amount_requests"]) else None)
    (root / "comparison-telemetry.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
                                                    encoding="utf-8")


def summarize(root, *, accept_codex_review=False):
    comparison_path = root / "comparison.json"
    human_path = root / "human-review.json"
    human = read(human_path) if human_path.exists() else None
    codex_path = root / "codex-review.json"
    codex = read(codex_path) if codex_path.exists() else None
    if human and human.get("reviewer_kind", "human") != "human":
        raise ValueError("Human review receipt must identify a human reviewer")
    if codex and codex.get("reviewer_kind") != "codex":
        raise ValueError("Codex review receipt must identify Codex as the reviewer")
    review = human or (codex if accept_codex_review else None)
    first_gate = {gate: artifact_status(root / "gates" / f"{gate}.json") for gate in GATES}
    gate_status = {gate: ("通过（补验）" if artifact_status(root / "gates" / f"{gate}-recovered.json") == "通过"
                         else first_gate[gate]) for gate in GATES}
    first_live = {arm: {name: artifact_status(root / "live" / arm / f"{name}.json") for name in LIVE}
                  for arm in ARMS}
    live_status = {arm: {name: next((state for stage in ("live-final", "live-rescored", "live-recheck", "live")
                                    if (state := artifact_status(root / stage / arm / f"{name}.json")) != "待验收"),
                                   "待验收") for name in LIVE} for arm in ARMS}
    comparison = read(comparison_path) if comparison_path.exists() else None
    arm, reasons = comparison_decision(comparison, review) if comparison else ("pending", ["对照结果尚未汇总"])
    if arm == "candidate" and "失败" in live_status["candidate"].values():
        arm, reasons = "baseline", ["候选模型未通过真实联网或补查验收"]
    selected = ARMS.get(arm)
    complete = (selected is not None and all(value.startswith("通过") for value in gate_status.values())
                and all(value == "通过" for value in live_status[arm].values())
                and review is not None and review["task_count"] == 4)
    result = {"complete": complete, "preliminary_arm": arm, "recommended_model": selected if complete else None,
              "reasons": reasons, "quality_gate": gate_status, "first_quality_gate": first_gate,
              "live": live_status, "first_live": first_live,
              "human_review_pairs": human["task_count"] if human else 0,
              "codex_review_pairs": codex["task_count"] if codex else 0,
              "accepted_review_kind": review.get("reviewer_kind", "human") if review else None}
    write(root / "closeout.json", result)
    lines = ["# DeepResearch 评测结项", "", f"状态为{'结项' if complete else '验收中'}。",
             f"模型结果为 {selected or '待判定'}{'（暂定）' if selected and not complete else ''}。",
             "", "## 验收结果", "", "| 检查 | 结果 |", "| --- | --- |"]
    lines += [f"| 质量门禁 {name} | {value} |" for name, value in gate_status.items()]
    lines += [f"| 质量门禁 {name} 首次运行 | {value} |" for name, value in first_gate.items()
              if value != gate_status[name]]
    lines += [f"| {ARMS[arm]} {name} | {value} |" for arm, values in live_status.items()
              for name, value in values.items()]
    lines += [f"| {ARMS[arm]} {name} 首次尝试 | {value} |" for arm, values in first_live.items()
              for name, value in values.items() if value != live_status[arm][name]]
    lines.append(f"| 独立人工盲评 | {result['human_review_pairs']}/4 对 |")
    if codex:
        lines.append(f"| Codex 匿名复核 | {result['codex_review_pairs']}/4 对 |")
    for gate in ("research", "stability"):
        recovered = root / "gates" / f"{gate}-recovered.json"
        if recovered.exists():
            detail = read(recovered)
            before, after = detail["initial_summary"], detail["summary"]
            description = "保留首轮成功结果并补验失败题" if gate == "research" else "重新执行完整九次稳定性评测"
            lines += ["", f"{gate} 首轮 {before['passed_count']}/{before['case_count']}，"
                      f"{description}后为 {after['passed_count']}/{after['case_count']}。"
                      f" [补验回执](gates/{gate}-recovered.json)"]
    if comparison:
        export_pair_telemetry(root, comparison)
        lines += ["", "## 同题对照", "", "| 模型 | 通过数 | 事实覆盖 | 中位时延 | 每份合格报告估算 USD |",
                  "| --- | --- | --- | --- | --- |"]
        for name, scores in comparison["arms"].items():
            cover, seconds, cost = (scores[key] for key in ("mean_coverage", "median_seconds",
                                                            "estimated_usd_per_passing_report"))
            formatted = [f"{cover:.1%}" if cover is not None else "待评",
                         f"{seconds:.2f}s" if seconds is not None else "待评",
                         f"{cost:.4f}" if cost is not None else "未知"]
            lines.append(f"| {ARMS[name]} | {scores['passed']}/{scores['primary_graded']} | "+" | ".join(formatted)+" |")
        lines += ["", "| 生成模型 | 供应商 HTTP | 已知输入 Token | 已知输出 Token | 金额未知请求 |",
                  "| --- | --- | --- | --- | --- |"]
        for name, scores in comparison["arms"].items():
            usage = scores["generation_usage"]
            lines.append(f"| {ARMS[name]} | {usage['http']} | {usage['input_tokens']:,} | "
                         f"{usage['output_tokens']:,} | {usage['unknown_amount_requests']} |")
        budget = comparison["budget"]
        lines += ["", f"已记录 {budget['http']} 次供应商 HTTP。"
                  f"有用量的请求估算 {budget['known_estimated_usd']:.4f} 美元，"
                  f"金额未知请求的预留 {budget['unknown_reserved_usd']:.4f} 美元。实际账单未知。",
                  "", "[逐题数据](comparison.json) · [节点耗时与用量差值](comparison-telemetry.jsonl) · "
                  "[实验清单](manifest.json) · [逐请求账本](provider.sqlite)"]
    confirmation = root / "paired-transport-confirmation" / "results.json"
    if confirmation.exists():
        rows = read(confirmation)["results"]
        counts = {arm: sum(row[arm]["passed"] for row in rows) for arm in ARMS}
        lines += ["", f"两道主要受传输故障影响的同题补验，基线和候选分别通过 {counts['baseline']}/{len(rows)}"
                  f" 和 {counts['candidate']}/{len(rows)}，原始对照继续独立保留。"
                  " [对称补验结果](paired-transport-confirmation/results.json)"]
    if human:
        lines += ["", f"[人工盲评原件与揭盲结果](human-review.json)，评审人数 {human['reviewers']}。"]
    if codex:
        lines += ["", "[Codex 复核记录](codex-review-notes.md) · [揭盲结果](codex-review.json)"]
        if review is codex:
            lines += ["", "本轮按用户委托采用 Codex 匿名复核作为结项证据。评审由参与本轮实施的 Codex 完成，人工独立盲评完成数为 0。"]
    if reasons:
        lines += ["", "## 模型决策依据", "", *(f"- {reason}" for reason in reasons)]
    (root / "CLOSEOUT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--accept-codex-review", action="store_true")
    args = parser.parse_args()
    require_local_dir(args.output)
    print(json.dumps(summarize(args.output, accept_codex_review=args.accept_codex_review), ensure_ascii=False))


if __name__ == "__main__":
    main()
