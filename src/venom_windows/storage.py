"""Armazenamento local SQLite para a edição Windows.

Preserva as cinco camadas de memória do VENOM:
  - episodic    : eventos datados (conversas, tarefas, observações)
  - semantic    : fatos e conhecimentos (chave → valor + embeddings opcionais)
  - procedural  : habilidades reutilizáveis (nome + passos)
  - profile     : preferências do usuário
  - working     : estado efêmero da sessão atual

A aplicação continua funcional sem Supabase. Quando Supabase estiver
configurado, um sync job (``sync.py``, opcional) replica episódicas e
semânticas. Embeddings NÃO são calculados aqui — isso é feito pela camada
de modelos (``ultron.venom.models``) e persistido como blob JSON.

Schema versionado via PRAGMA ``user_version``.
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional


SCHEMA_VERSION = 1


_SCHEMA = """
CREATE TABLE IF NOT EXISTS episodic (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    meta_json TEXT,
    at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_episodic_session ON episodic(session_id, at);

CREATE TABLE IF NOT EXISTS semantic (
    id TEXT PRIMARY KEY,
    topic TEXT NOT NULL,
    value_json TEXT NOT NULL,
    source TEXT,
    embedding_json TEXT,
    at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_semantic_topic ON semantic(topic);

CREATE TABLE IF NOT EXISTS procedural (
    name TEXT PRIMARY KEY,
    steps_json TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS profile (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS working (
    session_id TEXT PRIMARY KEY,
    state_json TEXT NOT NULL,
    at REAL NOT NULL
);
"""


@dataclass
class EpisodicTurn:
    id: str
    session_id: str
    role: str
    content: str
    meta: Dict[str, Any]
    at: float


class LocalMemory:
    """Store SQLite persistente para as 5 camadas."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as cx:
            cx.executescript(_SCHEMA)
            cx.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        cx = sqlite3.connect(self.path)
        cx.row_factory = sqlite3.Row
        try:
            yield cx
            cx.commit()
        finally:
            cx.close()

    # -- episodic --------------------------------------------------------

    def append_turn(self, session_id: str, role: str, content: str,
                    meta: Optional[Dict[str, Any]] = None) -> str:
        turn_id = uuid.uuid4().hex
        at = time.time()
        with self._conn() as cx:
            cx.execute(
                "INSERT INTO episodic(id, session_id, role, content, meta_json, at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (turn_id, session_id, role, content,
                 json.dumps(meta or {}, ensure_ascii=False), at),
            )
        return turn_id

    def recent_turns(self, session_id: str, limit: int = 20) -> List[EpisodicTurn]:
        with self._conn() as cx:
            rows = cx.execute(
                "SELECT id, session_id, role, content, meta_json, at FROM episodic"
                " WHERE session_id = ? ORDER BY at DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        out: List[EpisodicTurn] = []
        for row in reversed(rows):   # cronológico ascendente
            try:
                meta = json.loads(row["meta_json"] or "{}")
            except json.JSONDecodeError:
                meta = {}
            out.append(EpisodicTurn(
                id=row["id"], session_id=row["session_id"], role=row["role"],
                content=row["content"], meta=meta, at=row["at"],
            ))
        return out

    # -- semantic --------------------------------------------------------

    def remember_fact(self, topic: str, value: Any, source: Optional[str] = None,
                      embedding: Optional[List[float]] = None) -> str:
        fid = uuid.uuid4().hex
        at = time.time()
        with self._conn() as cx:
            cx.execute(
                "INSERT INTO semantic(id, topic, value_json, source, embedding_json, at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (fid, topic,
                 json.dumps(value, ensure_ascii=False),
                 source,
                 json.dumps(embedding) if embedding is not None else None,
                 at),
            )
        return fid

    def recall_facts(self, topic: str, limit: int = 10) -> List[Dict[str, Any]]:
        with self._conn() as cx:
            rows = cx.execute(
                "SELECT id, topic, value_json, source, at FROM semantic"
                " WHERE topic = ? ORDER BY at DESC LIMIT ?",
                (topic, limit),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "topic": r["topic"],
                "value": json.loads(r["value_json"]),
                "source": r["source"],
                "at": r["at"],
            }
            for r in rows
        ]

    def forget_fact(self, fact_id: str) -> bool:
        with self._conn() as cx:
            cur = cx.execute("DELETE FROM semantic WHERE id = ?", (fact_id,))
            return cur.rowcount > 0

    # -- procedural ------------------------------------------------------

    def save_skill(self, name: str, steps: List[Dict[str, Any]]) -> None:
        at = time.time()
        with self._conn() as cx:
            cx.execute(
                "INSERT INTO procedural(name, steps_json, version, at)"
                " VALUES(?, ?, 1, ?)"
                " ON CONFLICT(name) DO UPDATE SET"
                " steps_json = excluded.steps_json,"
                " version = procedural.version + 1,"
                " at = excluded.at",
                (name, json.dumps(steps, ensure_ascii=False), at),
            )

    def get_skill(self, name: str) -> Optional[Dict[str, Any]]:
        with self._conn() as cx:
            row = cx.execute(
                "SELECT name, steps_json, version, at FROM procedural WHERE name = ?",
                (name,),
            ).fetchone()
        if row is None:
            return None
        return {
            "name": row["name"],
            "steps": json.loads(row["steps_json"]),
            "version": row["version"],
            "at": row["at"],
        }

    def list_skills(self) -> List[str]:
        with self._conn() as cx:
            rows = cx.execute("SELECT name FROM procedural ORDER BY name").fetchall()
        return [r["name"] for r in rows]

    # -- profile ---------------------------------------------------------

    def set_pref(self, key: str, value: Any) -> None:
        at = time.time()
        with self._conn() as cx:
            cx.execute(
                "INSERT INTO profile(key, value_json, at) VALUES(?, ?, ?)"
                " ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, at = excluded.at",
                (key, json.dumps(value, ensure_ascii=False), at),
            )

    def get_pref(self, key: str, default: Any = None) -> Any:
        with self._conn() as cx:
            row = cx.execute("SELECT value_json FROM profile WHERE key = ?", (key,)).fetchone()
        if row is None:
            return default
        return json.loads(row["value_json"])

    # -- working ---------------------------------------------------------

    def set_working(self, session_id: str, state: Dict[str, Any]) -> None:
        at = time.time()
        with self._conn() as cx:
            cx.execute(
                "INSERT INTO working(session_id, state_json, at) VALUES(?, ?, ?)"
                " ON CONFLICT(session_id) DO UPDATE SET state_json = excluded.state_json, at = excluded.at",
                (session_id, json.dumps(state, ensure_ascii=False), at),
            )

    def get_working(self, session_id: str) -> Dict[str, Any]:
        with self._conn() as cx:
            row = cx.execute(
                "SELECT state_json FROM working WHERE session_id = ?", (session_id,),
            ).fetchone()
        if row is None:
            return {}
        return json.loads(row["state_json"])

    def clear_working(self, session_id: str) -> bool:
        with self._conn() as cx:
            cur = cx.execute("DELETE FROM working WHERE session_id = ?", (session_id,))
            return cur.rowcount > 0


__all__ = ["LocalMemory", "EpisodicTurn", "SCHEMA_VERSION"]
