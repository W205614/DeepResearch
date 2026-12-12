import ast
import hashlib
from importlib import import_module
import json
import sqlite3
from pathlib import Path
import subprocess
import sys

import pytest

from backend.core.db import Database


def test_alembic_heads_from_console_entrypoint_can_import_application():
    result = subprocess.run(
        [sys.executable, "-I", "-c", "from alembic.config import main; main()", "heads"],
        cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert len(result.stdout.strip().splitlines()) == 1
    assert result.stdout.strip().endswith(" (head)")


@pytest.mark.asyncio
async def test_sqlite_upgrade_backfills_personal_owners_from_workspace_creator(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.executescript("""
            CREATE TABLE runs(
              id TEXT PRIMARY KEY,user_id TEXT NOT NULL,thread_id TEXT NOT NULL,topic TEXT,mode TEXT,
              status TEXT,created_at TEXT,updated_at TEXT,report TEXT DEFAULT '',sources TEXT DEFAULT '[]',
              validation TEXT DEFAULT '{}',error TEXT DEFAULT '',client_request_id TEXT,
              UNIQUE(user_id,client_request_id));
            CREATE TABLE memories(
              id TEXT PRIMARY KEY,user_id TEXT,kind TEXT,content TEXT,run_id TEXT DEFAULT '',created_at TEXT,
              vector TEXT DEFAULT '[]',UNIQUE(user_id,kind,run_id));
            CREATE TABLE workspaces(id TEXT PRIMARY KEY,name TEXT NOT NULL,created_by TEXT NOT NULL,created_at TEXT NOT NULL);
            INSERT INTO workspaces VALUES('shared','Shared','alice','today');
            INSERT INTO runs(id,user_id,thread_id,topic,mode,status,created_at,updated_at,client_request_id)
              VALUES('run','shared','thread','topic','quick','completed','today','today','request');
            INSERT INTO memories(id,user_id,kind,content,run_id,created_at)
              VALUES('preference','shared','preference','legacy preference','preference','today');
        """)

    db = Database(path)
    await db.init()

    assert (await db.one("SELECT created_by FROM runs WHERE id='run'"))["created_by"] == "alice"
    assert (await db.one("SELECT owner_subject FROM memories WHERE id='preference'"))["owner_subject"] == "alice"
    assert (await db.one("SELECT owner_subject FROM workspaces WHERE id='shared'"))["owner_subject"] == "alice"
    assert (await db.one("SELECT status FROM platform_users WHERE subject='alice'"))["status"] == "active"
    await db.execute("UPDATE workspaces SET owner_subject='bob' WHERE id='shared'")
    await db.execute("UPDATE platform_users SET status='disabled',revoked_before=99 WHERE subject='alice'")
    await db.init()
    assert (await db.one("SELECT created_by,owner_subject FROM workspaces WHERE id='shared'")) == {'created_by': 'alice', 'owner_subject': 'bob'}
    assert (await db.one("SELECT status,revoked_before FROM platform_users WHERE subject='alice'")) == {'status': 'disabled', 'revoked_before': 99}


def test_historical_migration_inputs_are_stable():
    # v0.1.13 imports these definitions at replay time. Even column order matters.
    expected = {
        "backend.core.postgres.POSTGRES_SCHEMA": "5a5d6e9e2bda9a9afcec800c695c1a2123b08e25913ca0d1a821b238c7a8ae36",
        "backend.core.consistency.DAILY_SCHEMA": "33a882000bc18db556f0fb4477068c78fb972d3266a713ea4ca218443ad00963",
        "backend.core.attachments.ATTACHMENT_SCHEMA": "b8a5601f499cf3dc733258f27937b699fc7c3a31d568f678fc91850d97874d2f",
        "backend.core.reliability.RUN_COLUMNS": "d196292ab2aa0e7f1fd794419bb8a315f838df69bd7879fc1a9e9652ba2f8184",
        "backend.core.reliability.SCHEMA": "3bca29d81e719ab114a43ff46fb89e3079f8229bc607d1b31b0820e80c2f553a",
        "backend.core.lifecycle_schema.SCHEMA": "404a0669c2c71c6439a4c394567499de922342549ce0fa7723aeddea60a06fdb",
        "backend.core.lifecycle_schema.PUBLICATION_COLUMNS": "03ca05a081818bcebe2423bf7c0494057f09187fb3c0551249bf115a3c88f231",
        "backend.core.lifecycle_schema.PUBLICATION_INDEXES": "5dbf1a55ef7464c19847d300f795c1ef66a762a2eff95b7f2771fc1d6a7b6e72",
        "backend.core.recovery_schema.SCHEMA": "405aa7cb11d9c5912d10c7aeb461dab5276402bf6790c5f1f87d053d6811c01b",
        "backend.core.usage_governance.USAGE_SCHEMA": "90275fcc089329f9528db2aefc2ba974fcd2efe841284e76f9abb39738c645f1",
        "backend.core.product_schema.SCHEMA": "ee0efaaeb62b268e9454ddedf1e3ca3ac96cdfa5180da5fb159e0ef5332d0b2f",
        "backend.core.platform_schema.PLATFORM_SCHEMA": "8be9cdd4eb3d638ffa0e979823fea12270d291b78a9d8c0e7f2bcfbd2cd4503a",
        "backend.core.platform_schema.EMBEDDING_SCHEMA": "f28207f4eb78cfa0ecb268d4dfff9885ad6343b53e42700751941b0296a790d9"
    }
    versions = Path(__file__).resolve().parents[1] / "migrations" / "versions"
    actual = {}
    for revision in versions.glob("*.py"):
        for node in ast.walk(ast.parse(revision.read_bytes())):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("backend."):
                for item in node.names:
                    value = getattr(import_module(node.module), item.name)
                    actual[f"{node.module}.{item.name}"] = hashlib.sha256(json.dumps(value).encode()).hexdigest()
    assert actual == expected, "Keep existing migration inputs immutable and add a new revision"
