"""Prepare permission-filtered conversation history for an internal research run."""

import json

from ..core.errors import ServiceError
from .document_access import require_sources


async def build_context(run, *, db, settings, providers, vectors) -> str:
    if run.get("data_policy") == "public":
        # Public search must never inherit private thread reports or memories.
        return ""
    owner_subject = run.get("created_by") or run["user_id"]
    member = await db.membership(run["user_id"], owner_subject)

    async def visible_history(row):
        if not settings.demo_mode and not member:
            return False
        if (not member or member["role"] != "admin") and row.get("created_by") != owner_subject:
            return False
        try:
            raw = row.get("sources") or "[]"
            await require_sources(db, run["user_id"], json.loads(raw) if isinstance(raw, str) else raw)
        except (ServiceError, ValueError, TypeError):
            return False
        return True

    preferences = await db.rows(
        """SELECT content FROM memories
        WHERE owner_subject=? AND kind='preference' ORDER BY created_at DESC LIMIT 20""",
        (owner_subject,),
    )
    profile = await db.one(
        "SELECT content FROM memories WHERE owner_subject=? AND kind='profile'", (owner_subject,)
    )
    history_params = (run["thread_id"], run["user_id"], run["id"])
    turn_index = await db.rows(
        """SELECT id,topic,status,created_by,sources FROM runs WHERE thread_id=? AND user_id=?
        AND id!=? AND status IN ('completed','insufficient') ORDER BY created_at DESC LIMIT ?""",
        history_params + (settings.conversation_turn_limit,),
    )
    detailed_history = await db.rows(
        """SELECT id,topic,report,status,created_by,sources FROM runs WHERE thread_id=? AND user_id=?
        AND id!=? AND status IN ('completed','insufficient') ORDER BY created_at DESC LIMIT ?""",
        history_params + (settings.conversation_recent_runs,),
    )
    turn_index = [row for row in turn_index if await visible_history(row)]
    detailed_history = [row for row in detailed_history if await visible_history(row)]
    summaries, seen = [], set()
    if await db.one("SELECT id FROM memories WHERE user_id=? AND kind='semantic' LIMIT 1", (run["user_id"],)):
        try:
            vector = (await providers.embed([run["topic"]]))[0]
            hits = await vectors.search(
                "memories", run["user_id"], vector, limit=3, thread_id=run["thread_id"]
            )
            for hit in hits:
                try:
                    score = float(hit.get("score", -1))
                except (TypeError, ValueError):
                    continue
                if score < settings.semantic_memory_min_score:
                    continue
                memory = await db.one(
                    """SELECT m.content,r.sources,r.created_by FROM memories m JOIN runs r ON r.id=m.run_id
                    WHERE m.id=? AND m.user_id=? AND r.user_id=? AND m.kind='semantic' AND r.thread_id=?""",
                    (hit["id"], run["user_id"], run["user_id"], run["thread_id"]),
                )
                if memory and await visible_history(memory) and memory["content"] not in seen:
                    seen.add(memory["content"])
                    summaries.append(
                        {"content": memory["content"], "similarity": round(score, 3), "_source_run": memory}
                    )
        except ServiceError as exc:
            await db.event(run["id"], "warning", {"message": str(exc)})
    # Embedding and vector lookups can outlive both workspace roles and document grants.
    member = await db.membership(run["user_id"], owner_subject)
    turn_index = [row for row in turn_index if await visible_history(row)]
    detailed_history = [row for row in detailed_history if await visible_history(row)]
    summaries = [
        {key: value for key, value in summary.items() if key != "_source_run"}
        for summary in summaries
        if await visible_history(summary["_source_run"])
    ]
    await db.event(
        run["id"],
        "memory_context",
        {
            "preferences": len(preferences),
            "session_runs": len(turn_index),
            "session_detail_runs": len(detailed_history),
            "semantic_memories": len(summaries),
            "semantic_min_score": settings.semantic_memory_min_score,
        },
    )
    return json.dumps(
        {
            "当前用户个人设定": profile["content"] if profile else "",
            "用户明确保存的偏好": [p["content"] for p in preferences],
            "会话问题索引_仅用于延续对话_不是新事实证据": [
                {"topic": h["topic"][:160], "status": h["status"]} for h in reversed(turn_index)
            ],
            "最近会话记录_仅用于延续对话_不是新事实证据": [
                {"topic": h["topic"], "report": h["report"][:1400], "status": h["status"]}
                for h in reversed(detailed_history)
            ],
            "相关语义记忆_仅供理解上下文_必须重新核查": summaries,
        },
        ensure_ascii=False,
    )[:14000]
