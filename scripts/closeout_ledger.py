"""OpenAI Standard pricing and the local closeout's cumulative HTTP budget."""
from contextlib import closing, contextmanager
from contextvars import ContextVar
import hashlib
import json
from pathlib import Path
import sqlite3

import httpx

from backend.core.reliability import ServiceError, estimate_tokens


# Rates in USD per million tokens, also microdollars per token.
PRICING = {
    "date": "2026-12-10", "source": "https://developers.openai.com/api/docs/pricing",
    "models": {"gpt-6.1-sol": [2, .1, 2.5, 10], "gpt-6.2-sol": [2, .1, 2.5, 10],
               "gpt-6.1-terra": [1, .05, 1.25, 5]},
    "search_microdollars": 10_000,
}
LIMITS = {"microdollars": 40_000_000, "http": 1000}
SCOPE = ContextVar("closeout_request_scope", default=None)


def dollars(microdollars):
    return microdollars / 1_000_000


class CloseoutLedger:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS policy(id INTEGER PRIMARY KEY CHECK (id=1), body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS requests(
                  id INTEGER PRIMARY KEY, scope TEXT NOT NULL, model TEXT NOT NULL, kind TEXT NOT NULL,
                  payload_sha256 TEXT NOT NULL, reserved_microdollars INTEGER NOT NULL,
                  status INTEGER, input_tokens INTEGER, output_tokens INTEGER, cached_tokens INTEGER,
                  search_calls INTEGER, estimated_microdollars INTEGER, settled_bound INTEGER);
            """)
            policy = json.dumps({"limits": LIMITS, "pricing": PRICING}, sort_keys=True)
            db.execute("INSERT OR IGNORE INTO policy VALUES (1,?)", (policy,))
            if db.execute("SELECT body FROM policy WHERE id=1").fetchone()[0] != policy:
                raise ValueError("Closeout budget or pricing differs from the existing ledger")

    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    def reserve(self, scope, kind, payload):
        model = payload["model"]
        if model not in PRICING["models"] or payload.get("service_tier", "default") != "default":
            raise ValueError("Model or tier is outside the frozen closeout pricing")
        if kind == "search" and payload.get("max_tool_calls") != 1:
            raise ValueError("The budget requires at most one hosted tool call per search request")
        output_bound = payload.get("max_completion_tokens", payload.get("max_output_tokens"))
        if type(output_bound) is not int or output_bound <= 0:
            raise ValueError("A finite output bound is required")
        # Hosted search can add input absent from the request body. Reserve against the context limit.
        input_bound = 1_050_000 if kind == "search" else estimate_tokens(payload)
        _, _, write_rate, output_rate = PRICING["models"][model]
        long_context = input_bound > 272_000
        reserved = int(input_bound * write_rate * (2 if long_context else 1)
                       + output_bound * output_rate * (1.5 if long_context else 1))
        reserved += PRICING["search_microdollars"] if kind == "search" else 0
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            count, charged = db.execute("SELECT count(*), coalesce(sum(coalesce(settled_bound,"
                                        "reserved_microdollars)),0) FROM requests").fetchone()
            if count >= LIMITS["http"] or charged + reserved > LIMITS["microdollars"]:
                raise ServiceError("Closeout budget exhausted before HTTP", code="evaluation_budget",
                                   retryable=False)
            return db.execute("INSERT INTO requests(scope,model,kind,payload_sha256,reserved_microdollars) "
                              "VALUES (?,?,?,?,?)", (scope, model, kind, hashlib.sha256(json.dumps(
                                  payload, sort_keys=True).encode()).hexdigest(), reserved)).lastrowid

    def settle(self, key, status, body):
        usage = body.get("usage") or {}
        tokens_in = usage.get("prompt_tokens", usage.get("input_tokens"))
        tokens_out = usage.get("completion_tokens", usage.get("output_tokens"))
        details = usage.get("prompt_tokens_details", usage.get("input_tokens_details")) or {}
        cached = details.get("cached_tokens")
        if not all(type(value) is int and value >= 0 for value in (tokens_in, tokens_out)):
            tokens_in = tokens_out = cached = None
        with closing(self.connect()) as db, db:
            row = db.execute("SELECT model,kind FROM requests WHERE id=?", (key,)).fetchone()
            searches = (sum(item.get("type") == "web_search_call" for item in body["output"])
                        if row["kind"] == "search" and isinstance(body.get("output"), list) else
                        None if row["kind"] == "search" else 0)
            estimate = bound = None
            if tokens_in is not None and searches is not None:
                rate, cached_rate, write_rate, out_rate = PRICING["models"][row["model"]]
                billable_cached = cached if type(cached) is int and 0 <= cached <= tokens_in else 0
                cached = billable_cached if billable_cached or cached == 0 else None
                input_factor, output_factor = (2, 1.5) if tokens_in > 272_000 else (1, 1)
                tool_and_output = searches * PRICING["search_microdollars"] + tokens_out * out_rate * output_factor
                estimate = round(((tokens_in - billable_cached) * rate + billable_cached * cached_rate)
                                 * input_factor + tool_and_output)
                bound = round(tokens_in * write_rate * input_factor + tool_and_output)
            db.execute("UPDATE requests SET status=?,input_tokens=?,output_tokens=?,cached_tokens=?,"
                       "search_calls=?,estimated_microdollars=?,settled_bound=? WHERE id=?",
                       (status, tokens_in, tokens_out, cached, searches, estimate, bound, key))

    @contextmanager
    def transport(self):
        original = httpx.AsyncClient.__init__

        async def before(request):
            if request.method != "POST" or "authorization" not in request.headers:
                return
            scope = SCOPE.get()
            endpoint = str(request.url)
            kinds = {"https://api.openai.com/v1/chat/completions": "llm",
                     "https://api.openai.com/v1/responses": "search"}
            if scope is None or endpoint not in kinds:
                raise ValueError("Unscoped or unpriced supplier call during closeout")
            request.extensions["closeout_attempt"] = self.reserve(scope, kinds[endpoint], json.loads(request.content))

        async def after(response):
            key = response.request.extensions.get("closeout_attempt")
            if key is not None:
                await response.aread()
                try:
                    body = response.json()
                except ValueError:
                    body = {}
                self.settle(key, response.status_code, body if isinstance(body, dict) else {})

        def initialize(client, *args, **kwargs):
            original(client, *args, **kwargs)
            client.event_hooks["request"].append(before)
            client.event_hooks["response"].append(after)

        httpx.AsyncClient.__init__ = initialize
        try:
            yield
        finally:
            httpx.AsyncClient.__init__ = original

    def totals(self, prefix=""):
        with closing(self.connect()) as db:
            rows = db.execute("SELECT * FROM requests WHERE substr(scope,1,?)=? ORDER BY id",
                              (len(prefix), prefix)).fetchall()
        unknown = sum(row["estimated_microdollars"] is None for row in rows)
        return {"http": len(rows), "unknown_amount_requests": unknown,
                "input_tokens": sum(row["input_tokens"] or 0 for row in rows),
                "output_tokens": sum(row["output_tokens"] or 0 for row in rows),
                "search_calls": sum(row["search_calls"] or 0 for row in rows),
                "known_estimated_usd": dollars(sum(row["estimated_microdollars"] or 0 for row in rows)),
                "unknown_reserved_usd": dollars(sum(row["reserved_microdollars"] for row in rows
                                                    if row["estimated_microdollars"] is None)),
                "budget_used_usd": dollars(sum(row["settled_bound"] if row["settled_bound"] is not None else
                                               row["reserved_microdollars"] for row in rows)),
                "actual_billed_usd": None}
