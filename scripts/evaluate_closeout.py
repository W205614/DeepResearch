"""Run the DeepResearch local evaluation closeout and retain reproducible evidence."""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
from statistics import mean, median
import subprocess
import sys
import time
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.core.config import Settings  # noqa: E402
from backend.core.db import now, uid  # noqa: E402
from backend.domain.models import RunRequest  # noqa: E402
from backend.research.graph import ResearchGraph  # noqa: E402
from backend.services.runtime import Runtime  # noqa: E402
from scripts import evaluate_answers, evaluate_research, pilot_evidence  # noqa: E402
from scripts.closeout_ledger import CloseoutLedger, PRICING, SCOPE  # noqa: E402
from scripts.closeout_live_checks import citation_checks, supplement_names_function  # noqa: E402
from scripts.evaluation_scope import scoped_evaluation  # noqa: E402


BASELINE = "gpt-6.1-sol"
CANDIDATE = "gpt-6.2-sol"
JUDGE = "gpt-6.1-terra"
ARMS = {"baseline": BASELINE, "candidate": CANDIDATE}
REPEATED = ("conflict-1", "compare-3", "single-5")
FIXED = "eval/research_quality_cases.json"
EXTENSIONS = "eval/research_quality_extensions.json"
PUBLIC = "eval/closeout_public_cases.json"
PAIR_IDS = {*REPEATED, "refusal-1", "negation-1", "injection-1"}
OFFICIAL_URL = "https://www.postgresql.org/docs/17/queries-order.html"
TUTORIAL_URL = "https://pgexp.pgsql.cc/en/05-order-by/"
OFFICIAL_QUESTION = ("请仅引用 PostgreSQL 17 官方原文，判断未指定 ORDER BY 时是否保证行顺序，"
                     "以及指定 ORDER BY 但未写 ASC 或 DESC 时默认方向。")
CROSS_SOURCE_QUESTION = ("请用 PostgreSQL 17 官方文档和至少一个独立 PostgreSQL 教程交叉核实："
                         "ORDER BY 未指定 ASC 或 DESC 时默认什么方向？在同一结论引用两个独立网站。")
SUPPLEMENT_QUESTION = (f"初稿只允许 postgresql.org，先依 {OFFICIAL_URL} 核实 ORDER BY 默认方向。"
                       "第二项待查：独立教程《Postgres by Example》的 ORDER BY 英文示例用什么函数按表名长度排序？"
                       "第二项需要该教程原文，初稿证据不够就保留为待确认。")


def read(path):
    return json.loads(Path(path).read_bytes())


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def manifest():
    source = hashlib.sha256()
    for path in sorted([*Path("backend").rglob("*.py"), Path("uv.lock"), Path(__file__),
                        Path("scripts/closeout_ledger.py"), Path("scripts/closeout_live_checks.py"), Path("scripts/evaluate_research.py"),
                        Path("scripts/evaluate_answers.py")]):
        source.update(path.as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    cases = [case for case in read(FIXED) if case["id"] in PAIR_IDS] + read(PUBLIC)
    if len(cases) != 10 or len({case["id"] for case in cases}) != 10:
        raise ValueError("The closeout requires ten unique cases")
    settings = Settings()
    effective = settings.model_dump(mode="json", include={"llm_extra_body", "llm_context_tokens",
                                                            "llm_reasoning_effort", "max_search_calls",
                                                            "max_run_reserved_tokens", "max_run_llm_calls"})
    return {"base_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
            "source_sha256": source.hexdigest(), "cases": cases, "cases_sha256": digest(cases),
            "suite_sha256": {path: pilot_evidence.sha256_file(Path(path)) for path in
                             (FIXED, EXTENSIONS, "eval/answer_quality_cases.json")},
            "effective_config_sha256": digest(effective), "models": ARMS, "judge": JUDGE,
            "repeated_cases": REPEATED, "pricing": PRICING}


def supplier_model(model):
    # Keep generation and grading in separate phases with one effective model per phase.
    os.environ["LLM_MODEL_ID"] = model
    settings = Settings()
    if (settings.llm_provider != "openai" or settings.llm_base_url.rstrip("/") != "https://api.openai.com/v1"
            or not settings.llm_api_key.get_secret_value()):
        raise ValueError("The local closeout requires a configured official OpenAI model endpoint")
    return settings


@scoped_evaluation
async def generate(case, root, *, live=False, supplement=False):
    trust_overrides = ({"postgresql.org": "PostgreSQL project official documentation"} if live else
                       {"fixtures.example.org": "authored evaluation fixture"})
    settings = Settings(demo_mode=False, database_url="", queue_backend="local", document_scan_mode="disabled",
                        object_store_backend="filesystem", data_dir=root, task_log_level="WARNING",
                        source_trust_overrides=json.dumps(trust_overrides),
                        max_run_seconds=600)
    runtime = await Runtime(settings, isolated_mode=True).start()
    try:
        if not live:
            sources = {f"https://fixtures.example.org/{case['id']}/{i}": source
                       for i, source in enumerate(case["evidence"])}

            async def search(query, run_id):
                cached = await runtime.db.one("SELECT result FROM search_cache WHERE run_id=? AND query=?",
                                              (run_id, query))
                if cached:
                    return json.loads(cached["result"])
                if not await runtime.db.reserve_search(run_id, settings.max_search_calls):
                    return []
                rows = [{"url": url, "name": source["title"]} for url, source in sources.items()]
                await runtime.db.execute("INSERT OR REPLACE INTO search_cache(run_id,query,result) VALUES(?,?,?)",
                                         (run_id, query, json.dumps(rows)))
                return rows

            graph = ResearchGraph(settings, runtime.db, runtime.providers, runtime.vectors, runtime.documents)

            async def read_fixture(url):
                graph.agents.require("web_fetch")
                return sources[url]["text"]

            runtime.providers.search = search
            graph.read_web = read_fixture
            runtime.graph = graph.build(runtime.checkpointer)
        await runtime.db.ensure_personal_workspace("evaluator", "Closeout evaluation", (0, 2))
        started = time.monotonic()
        run = await runtime.create("evaluator", RunRequest(data_policy="public", topic=case["question"],
                                                           mode="deep", client_request_id=uid()))
        await runtime.tasks[run["id"]]
        seconds = round(time.monotonic() - started, 3)
        result = await runtime.db.owned_run(run["id"], "evaluator")
        nodes = [json.loads(row["data"])["node"] for row in await runtime.db.rows(
            "SELECT data FROM events WHERE run_id=? AND type='node_end'", (run["id"],))]
        artifact = {"id": case["id"], "run_id": run["id"], "status": result["status"], "report": result["report"],
                "sources": result["sources"], "validation": result["validation"], "nodes": nodes,
                "error_info": result.get("error_info"), "seconds": seconds}
        if supplement:
            artifact["supplement"] = await run_supplement(runtime, result)
        return artifact
    finally:
        await runtime.close()


async def run_supplement(runtime, parent):
    target = next((row for row in parent["validation"].get("requirements", [])
                   if row["status"] != "answered" and re.search(r"长度|length|教程|example", row["text"], re.I)), None)
    if target is None:
        return {"passed": False, "reason": "no_matching_pending_requirement"}
    stored = await runtime.db.one("SELECT report,sources,validation,created_by FROM runs WHERE id=?", (parent["id"],))
    basis = hashlib.sha256("\n".join(stored[key] for key in ("report", "sources", "validation")).encode()).hexdigest()
    child_id, timestamp = uid(), now()
    # Insert the command in the isolated database at the Java-to-worker boundary.
    await runtime.db.execute("""INSERT INTO runs(id,user_id,thread_id,topic,mode,status,created_at,updated_at,
      client_request_id,created_by,data_policy,deadline_at,related_run_id,supplement_requirement_id,supplement_url,
      supplement_basis,supplement_query) VALUES (?,?,?,?,'deep','queued',?,?,?,?,'public',?,?,?,?,?,?)""",
        (child_id, "evaluator", parent["thread_id"], parent["topic"], timestamp, timestamp, uid(), stored["created_by"], time.time() + 600,
         parent["id"], target["id"], TUTORIAL_URL, basis, "Postgres by Example ORDER BY length(tablename)"))
    await runtime.schedule(child_id)
    await runtime.tasks[child_id]
    child = await runtime.db.owned_run(child_id, "evaluator")
    after = await runtime.db.one("SELECT report,sources,validation,created_by FROM runs WHERE id=?", (parent["id"],))
    validation = child["validation"]
    tutorial_ids = {row["id"] for row in child["sources"] if row.get("url", "").rstrip("/") == TUTORIAL_URL.rstrip("/")
                    and row.get("access") == "fulltext" and "length(tablename)" in row.get("text", "").lower()}
    checks = {"parent_preserved": after == stored,
              "merged": validation.get("supplement", {}).get("merged") is True,
              "complete": validation.get("quality") == "complete",
              "target_answered": any(row["id"] == target["id"] and row["status"] == "answered"
                                     for row in validation.get("requirements", [])),
              "tutorial_present": bool(tutorial_ids),
              "report_names_function": supplement_names_function(validation, target["id"], tutorial_ids)}
    return {"passed": all(checks.values()), "checks": checks, "target": target["id"],
            "report": child["report"], "sources": child["sources"], "validation": validation,
            "error_info": child.get("error_info"), "run_id": child_id}


def supported_facts(report, checks):
    claims = [re.sub(r"\[[WL]-[a-f0-9]+\]", "", line).strip() for line in report.splitlines()
              if re.search(r"\[[WL]-[a-f0-9]+\]", line) and not line.startswith("- [")]
    return len({" ".join(claims[check["index"]].casefold().split()) for check in checks
                if check["supported"] and 0 <= check["index"] < len(claims)})


async def attempt(directory, ledger, scope, action):
    """Keep failed attempts as evidence and leave successful saved outputs reusable."""
    if directory.exists():
        return read(directory)
    token = SCOPE.set(scope)
    started = time.monotonic()
    try:
        result = await action()
    except Exception as exc:
        result = {"status": "failed", "passed": False, "error_category": type(exc).__name__,
                  "error_code": getattr(exc, "code", None), "seconds": round(time.monotonic() - started, 3)}
    finally:
        SCOPE.reset(token)
    result["accounting_scope"] = scope
    result["usage"] = ledger.totals(scope)
    write(directory, result)
    print(json.dumps({"scope": scope, "status": result.get("status"), "passed": result.get("passed"),
                      "error_code": result.get("error_code"), "http": result["usage"]["http"]}), flush=True)
    return result


async def baseline_gate(root, ledger, phase):
    supplier_model(BASELINE)
    token = SCOPE.set(f"gate/{phase}/")
    directory = root / "gates"
    directory.mkdir(exist_ok=True)
    output = directory / f"{phase}.json"
    try:
        if output.exists():
            return read(output)["summary"]["passed"]
        if phase == "answers":
            return await evaluate_answers.main_async(argparse.Namespace(
                cases="eval/answer_quality_cases.json", output=str(output))) == 0
        stability = phase == "stability"
        return await evaluate_research.main(argparse.Namespace(
            cases=EXTENSIONS if phase == "extensions" else FIXED, output=str(output),
            only=",".join(REPEATED) if stability else None, repetitions=3 if stability else 1,
            require_all=stability, live=False, external_results=None, debug_fixed_failures=False)) == 0
    except RuntimeError:
        if output.exists():
            return False
        raise
    finally:
        SCOPE.reset(token)
        write(directory / f"{phase}-usage.json", ledger.totals(f"gate/{phase}/"))


def pair_specs(cases):
    for case in cases:
        for repeat in range(1, 4 if case["id"] in REPEATED else 2):
            yield case, repeat


async def paired(root, ledger, cases, phase, arm):
    model = ARMS[arm]
    supplier_model(model if phase == "generate" else JUDGE)
    semaphore = asyncio.Semaphore(3)

    async def one(case, repeat):
        async with semaphore:
            case_id = case["id"]
            directory = root / "generation" / arm / str(repeat)
            artifact = directory / f"{case_id}.json"
            scope = f"pair/{phase}/{arm}/{repeat}/{case_id}/"
            if phase == "generate":
                await attempt(artifact, ledger, scope,
                              lambda: generate(case, root / "state" / uuid4().hex))
                return
            result = read(artifact)

            async def score():
                if result["status"] not in {"completed", "insufficient"}:
                    return {"status": result["status"], "passed": False, "error_code": "generation_failed"}
                review_root = root / "state" / uuid4().hex
                verdict = await evaluate_research.evaluate(case, review_root, external_results=directory)
                checks = read(review_root / case_id / "review.json")
                verdict["supported_unique_facts"] = supported_facts(result["report"], checks["checks"])
                verdict["review"] = checks
                return verdict

            await attempt(root / "scores" / arm / str(repeat) / f"{case_id}.json", ledger, scope, score)

    await asyncio.gather(*(one(case, repeat) for case, repeat in pair_specs(cases)))


def report(root, ledger, cases):
    rows = []
    for case, repeat in pair_specs(cases):
        pair = {"id": case["id"], "repeat": repeat, "critical": case["critical"]}
        for arm, model in ARMS.items():
            suffix = Path(arm) / str(repeat) / f"{case['id']}.json"
            generated = root / "generation" / suffix
            scored = root / "scores" / suffix
            if not generated.exists() or not scored.exists():
                continue
            g, s = read(generated), read(scored)
            pair[arm] = {"model": model, "generation": str(generated), "score": str(scored),
                         "generated_status": g["status"], "generation_seconds": g["seconds"],
                         "generation_usage": g["usage"], "scoring_usage": s["usage"],
                         **{key: s.get(key) for key in ("passed", "status", "support", "coverage",
                                                      "refusal_appropriate", "supported_unique_facts", "error_code")}}
        if all(arm in pair for arm in ARMS):
            pair["delta"] = {key: pair["candidate"][key] - pair["baseline"][key] for key in
                             ("generation_seconds", "coverage", "support", "supported_unique_facts")
                             if all(pair[arm][key] is not None for arm in ARMS)}
        rows.append(pair)
    totals = {}
    for arm in ARMS:
        primary = [row[arm] for row in rows if row["repeat"] == 1 and arm in row]
        attempts = [row[arm] for row in rows if arm in row]
        passed = sum(row["passed"] is True for row in primary)
        usage = ledger.totals(f"pair/generate/{arm}/")
        cost = usage["known_estimated_usd"] if not usage["unknown_amount_requests"] else None
        totals[arm] = {"primary_graded": len(primary), "passed": passed,
                       "mean_coverage": mean(row["coverage"] or 0 for row in primary) if primary else None,
                       "median_seconds": median(row["generation_seconds"] for row in primary) if primary else None,
                       "slowest_seconds": max((row["generation_seconds"] for row in attempts), default=None),
                       "critical_or_repeat_failures": [f"{row['id']}/{row['repeat']}" for row in rows
                           if arm in row and (row["critical"] or row["repeat"] > 1) and not row[arm]["passed"]],
                       "generation_usage": usage, "scoring_usage": ledger.totals(f"pair/grade/{arm}/"),
                       "estimated_usd_per_passing_report": cost / sum(row["passed"] is True for row in attempts)
                       if cost is not None and any(row["passed"] is True for row in attempts) else None}
    summary = {"arms": totals, "pairs": rows, "budget": ledger.totals()}
    write(root / "comparison.json", summary)
    (root / "comparison.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
                                          encoding="utf-8")
    return summary


def prepare_review(root, cases):
    private = root / "review-input"
    tasks, submissions = [], []
    for case in cases:
        if not case["id"].startswith("public-"):
            continue
        refs = []
        for index, source in enumerate(case["evidence"]):
            path = private / case["id"] / f"source-{index+1}.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"# {source['title']}\n\n{source['url']}\n\n{source['text']}\n", encoding="utf-8")
            refs.append(str(path))
        tasks.append({"id": case["id"], "question": case["question"], "source_files": refs,
                      "success_criteria": "；".join(case["expected_facts"])})
        for arm in ARMS:
            run = read(root / "generation" / arm / "1" / f"{case['id']}.json")
            path = private / case["id"] / f"{arm}.md"
            original = run.get("report") or f"未生成报告。任务状态：{run['status']}。"
            path.write_text(original, encoding="utf-8")
            submissions.append({"task_id": case["id"], "arm": arm, "file": str(path),
                                "elapsed_seconds": max(.001, run["seconds"]), "model_cost_amount": None})
    write(private / "tasks.json", {"suite_id": "deepresearch-closeout", "comparison": "models", "tasks": tasks})
    write(private / "submissions.json", {"submissions": submissions})
    result = pilot_evidence.prepare(argparse.Namespace(tasks=private / "tasks.json",
        submissions=private / "submissions.json", review_dir=root / "blind-review", private_dir=root / "review-key"))
    print(json.dumps(result, ensure_ascii=False), flush=True)


async def live_checks(root, ledger, arm, stage="live"):
    supplier_model(ARMS[arm])
    runs = {}
    for case_id, question in (("official", OFFICIAL_QUESTION), ("cross-source", CROSS_SOURCE_QUESTION),
                              ("supplement", SUPPLEMENT_QUESTION)):
        async def validate():
            result = await generate({"id": case_id, "question": question}, root / "state" / uuid4().hex,
                                    live=True, supplement=case_id == "supplement")
            if case_id == "supplement":
                result["passed"] = result["supplement"]["passed"]
                return result
            result["citation_check"] = citation_checks(case_id, result)
            result["passed"] = result["citation_check"]["passed"]
            return result

        previous = root / "live" / arm / f"{case_id}.json"
        if stage == "live-recheck" and previous.exists() and read(previous)["passed"]:
            runs[case_id] = read(previous)
        else:
            runs[case_id] = await attempt(root / stage / arm / f"{case_id}.json", ledger,
                                          f"{stage}/{arm}/{case_id}/", validate)
    return all(result["passed"] for result in runs.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("command", choices=("freeze", "probe", "gate", "generate", "grade", "live", "live-recheck",
                                            "report", "blind", "unblind"))
    parser.add_argument("--arm", choices=ARMS)
    parser.add_argument("--suite", choices=("answers", "research", "stability", "extensions"))
    args = parser.parse_args()
    root = args.output.resolve()
    pilot_evidence.require_local_dir(root)
    frozen = root / "manifest.json"
    current = manifest()
    if args.command == "freeze":
        if frozen.exists():
            parser.error("This round is already frozen")
        write(frozen, current)
        print(current["cases_sha256"])
        return 0
    if digest(read(frozen)) != digest(current):
        parser.error("Frozen source/configuration or fixtures have drifted")
    ledger = CloseoutLedger(root / "provider.sqlite")
    cases = current["cases"]
    if args.command == "report":
        print(json.dumps(report(root, ledger, cases)["arms"], ensure_ascii=False))
    elif args.command == "blind":
        prepare_review(root, cases)
    elif args.command == "unblind":
        print(pilot_evidence.summarize(argparse.Namespace(review_dir=root / "blind-review",
            private_dir=root / "review-key", output=root / "human-review.json")))
    else:
        with ledger.transport():
            if args.command == "probe":
                async def probe():
                    for model in (*ARMS.values(), JUDGE):
                        settings = supplier_model(model)
                        async def query():
                            import httpx
                            async with httpx.AsyncClient(timeout=45) as client:
                                response = await client.post("https://api.openai.com/v1/chat/completions",
                                    headers={"Authorization": "Bearer " + settings.llm_api_key.get_secret_value()},
                                    json={"model": model, "messages": [{"role": "user", "content": "Reply OK."}],
                                          "max_completion_tokens": 128, "reasoning_effort": "low",
                                          "service_tier": "default"})
                                return {"status": response.status_code, "passed": response.is_success,
                                        "reported_model": response.json().get("model")}
                        result = await attempt(root / "probes" / f"{model}.json", ledger, f"probe/{model}/", query)
                        if not result["passed"]:
                            return 1
                    return 0
                return asyncio.run(probe())
            if args.command == "gate" and args.suite:
                return 0 if asyncio.run(baseline_gate(root, ledger, args.suite)) else 1
            if args.command in {"live", "live-recheck"} and args.arm:
                return 0 if asyncio.run(live_checks(root, ledger, args.arm, args.command)) else 1
            if args.command in {"generate", "grade"} and args.arm:
                asyncio.run(paired(root, ledger, cases, args.command, args.arm))
            else:
                parser.error("Provide --suite for gate or --arm for generate and grade")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
