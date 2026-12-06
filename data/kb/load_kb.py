"""Load the knowledge base (data/kb/*.md) into the shared SQLite file.

Contract: contracts/data/knowledge-base.md (and inbox.md for the inbox table). Stdlib only.

    python3 data/kb/load_kb.py [--db PATH] [--kb-dir DIR]

One transaction per run: schema migrations, then the files. Any error rolls back everything.
The same files always give the same rows; a second run with unchanged files writes nothing.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sqlite3
import sys
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
DEFAULT_DB = "data/var/bhl.db"
SKIP_FILES = {"README.md"}

# Keys other zones read from kb_params (contracts/data/knowledge-base.md); a load without one of them fails.
REQUIRED_PARAMS = {
    "casualty_points", "casualty_cap", "waiting_points_per_min", "waiting_cap", "score_combine", "request_level",
    "tie_break", "loss_limit", "partial_cut_order", "overdue_factor", "post_x_km", "post_y_km", "distance",
}


class LoadError(Exception):
    """The files or the database are not in a state the loader accepts. Nothing was written."""


# ---------------------------------------------------------------- schema migrations

# Append new steps at the end; never edit a step that has been released. Each is a list of statements.
MIGRATIONS: list[list[str]] = [
    [  # 1: every table of contracts/data/inbox.md and contracts/data/knowledge-base.md
        """CREATE TABLE inbox (
             id           INTEGER PRIMARY KEY,
             text         TEXT    NOT NULL,
             kind         TEXT CHECK (kind IN ('clear', 'noisy', 'incomplete', 'repeat')),
             received_at  TEXT    NOT NULL,
             status       TEXT    NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'done', 'failed')),
             attempts     INTEGER NOT NULL DEFAULT 0,
             error        TEXT,
             processed_at TEXT)""",
        "CREATE INDEX inbox_status ON inbox (status, id)",
        """CREATE TABLE kb_sections (
             id        TEXT PRIMARY KEY,
             file      TEXT NOT NULL,
             slug      TEXT NOT NULL,
             title     TEXT NOT NULL,
             text      TEXT NOT NULL,
             version   INTEGER NOT NULL,
             hash      TEXT NOT NULL,
             loaded_at TEXT NOT NULL)""",
        """CREATE TABLE kb_section_versions (
             section_id TEXT    NOT NULL,
             version    INTEGER NOT NULL,
             hash       TEXT    NOT NULL,
             title      TEXT    NOT NULL,
             raw        TEXT    NOT NULL,
             loaded_at  TEXT    NOT NULL,
             PRIMARY KEY (section_id, version))""",
        "CREATE VIRTUAL TABLE kb_fts USING fts5(title, text, content = 'kb_sections', content_rowid = 'rowid')",
        """CREATE TABLE urgency_levels (
             id          TEXT PRIMARY KEY,
             points      REAL NOT NULL,
             description TEXT NOT NULL,
             source      TEXT NOT NULL DEFAULT 'assumed',
             kb_ref      TEXT NOT NULL REFERENCES kb_sections(id))""",
        """CREATE TABLE items (
             sku            TEXT PRIMARY KEY,
             name           TEXT NOT NULL,
             unit           TEXT NOT NULL,
             unit_weight_kg REAL NOT NULL,
             urgency_level  TEXT NOT NULL REFERENCES urgency_levels(id),
             source         TEXT NOT NULL DEFAULT 'assumed',
             kb_ref         TEXT NOT NULL REFERENCES kb_sections(id))""",
        """CREATE TABLE item_aliases (
             alias TEXT PRIMARY KEY,
             sku   TEXT NOT NULL REFERENCES items(sku))""",
        """CREATE TABLE kb_params (
             key        TEXT PRIMARY KEY,
             value_num  REAL,
             value_text TEXT,
             unit       TEXT,
             source     TEXT NOT NULL DEFAULT 'assumed',
             kb_ref     TEXT NOT NULL REFERENCES kb_sections(id),
             CHECK ((value_num IS NULL) <> (value_text IS NULL)))""",
        """CREATE TABLE drone_types (
             type_id         TEXT PRIMARY KEY,
             name            TEXT NOT NULL,
             payload_kg      REAL NOT NULL,
             range_km        REAL NOT NULL,
             battery_reserve REAL NOT NULL,
             round_trip      INTEGER NOT NULL,
             speed_kmh       REAL NOT NULL,
             source          TEXT NOT NULL DEFAULT 'assumed',
             kb_ref          TEXT NOT NULL REFERENCES kb_sections(id))""",
        """CREATE TABLE spool_types (
             type_id      TEXT PRIMARY KEY,
             length_km    REAL NOT NULL,
             weight_kg    REAL NOT NULL,
             slack_factor REAL NOT NULL,
             spent        INTEGER NOT NULL,
             source       TEXT NOT NULL DEFAULT 'assumed',
             kb_ref       TEXT NOT NULL REFERENCES kb_sections(id))""",
    ],
]

OUR_TABLES = ("inbox", "kb_sections", "kb_section_versions", "kb_fts", "urgency_levels", "items", "item_aliases",
              "kb_params", "drone_types", "spool_types")


def migrate(conn: sqlite3.Connection, now: str) -> list[int]:
    """Apply the schema steps not yet recorded. Runs inside the caller's transaction."""
    conn.execute("CREATE TABLE IF NOT EXISTS kb_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)")
    done = {r[0] for r in conn.execute("SELECT version FROM kb_migrations")}
    if not done:
        existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        stray = sorted(existing & set(OUR_TABLES))
        if stray:
            raise LoadError(
                f"the database already has {', '.join(stray)} but no kb_migrations record: it was made by a test "
                "stub or by hand. Delete the file (or its copies of these tables) and run the loader again."
            )
    applied = []
    for version, statements in enumerate(MIGRATIONS, start=1):
        if version in done:
            continue
        for sql in statements:
            conn.execute(sql)
        conn.execute("INSERT INTO kb_migrations (version, applied_at) VALUES (?, ?)", (version, now))
        applied.append(version)
    return applied


# ---------------------------------------------------------------- parsing

HEADING = re.compile(r"^## (?P<title>.+?) \{#(?P<slug>[a-z0-9]+(?:-[a-z0-9]+)*)\}\s*$")
ANY_H2 = re.compile(r"^## ")
FENCE = re.compile(r"^```")
TOML_BLOCK = re.compile(r"^```toml[ \t]*\n(?P<body>.*?)^```[ \t]*$\n?", re.M | re.S)

# Allowed fields per toml table: name -> (python types). Required unless listed in OPTIONAL.
NUM = (int, float)
FIELDS = {
    "urgency_levels": {"id": str, "points": NUM, "description": str, "source": str},
    "items": {"sku": str, "name": str, "unit": str, "unit_weight_kg": NUM, "urgency_level": str, "source": str,
              "aliases": list},
    "drone_types": {"type_id": str, "name": str, "payload_kg": NUM, "range_km": NUM, "battery_reserve": NUM,
                    "round_trip": bool, "speed_kmh": NUM, "source": str},
    "spool_types": {"type_id": str, "length_km": NUM, "weight_kg": NUM, "slack_factor": NUM, "spent": bool,
                    "source": str},
}
OPTIONAL = {"source", "aliases"}
KEYS = {"urgency_levels": "id", "items": "sku", "drone_types": "type_id", "spool_types": "type_id"}
PARAM_FIELDS = {"value", "unit", "source"}


@dataclass
class Section:
    id: str
    file: str
    slug: str
    title: str
    text: str
    raw: str
    hash: str
    data: dict = field(default_factory=dict)


@dataclass
class KB:
    sections: list[Section] = field(default_factory=list)
    rows: dict[str, list[dict]] = field(default_factory=lambda: {t: [] for t in FIELDS})
    params: list[dict] = field(default_factory=list)
    aliases: dict[str, str] = field(default_factory=dict)


def _split_sections(path: Path, text: str) -> list[tuple[str, str, str]]:
    """(title, slug, raw markdown) per `## ` section; fenced code is never taken for a heading."""
    out, current, in_fence = [], None, False
    for n, line in enumerate(text.splitlines(keepends=True), start=1):
        if FENCE.match(line):
            in_fence = not in_fence
        if not in_fence and ANY_H2.match(line):
            m = HEADING.match(line.rstrip("\n"))
            if not m:
                raise LoadError(f"{path.name}:{n}: a section heading needs a stable id: '## Title {{#slug}}' "
                                f"with slug in a-z, 0-9 and '-'; got {line.strip()!r}")
            current = [m["title"].strip(), m["slug"], [line]]
            out.append(current)
        elif current is not None:
            current[2].append(line)
    if in_fence:
        raise LoadError(f"{path.name}: a ``` fence is not closed")
    return [(t, s, "".join(lines).rstrip() + "\n") for t, s, lines in out]


def _check_fields(where: str, table: str, row: dict) -> dict:
    allowed = FIELDS[table]
    unknown = set(row) - set(allowed)
    if unknown:
        raise LoadError(f"{where}: [[{table}]] has unknown field(s) {sorted(unknown)}; allowed: {sorted(allowed)}")
    missing = set(allowed) - OPTIONAL - set(row)
    if missing:
        raise LoadError(f"{where}: [[{table}]] misses {sorted(missing)}")
    for name, value in row.items():
        typ = allowed[name]
        ok = isinstance(value, typ) and not (typ is NUM and isinstance(value, bool))
        if not ok:
            raise LoadError(f"{where}: [[{table}]] {name} = {value!r} has the wrong type")
    if table == "items" and not all(isinstance(a, str) and a.strip() for a in row.get("aliases", [])):
        raise LoadError(f"{where}: aliases of {row['sku']!r} must be non-empty strings")
    return row


def parse(kb_dir: Path) -> KB:
    """Read and validate every file. Writes nothing."""
    kb, seen_sections = KB(), set()
    files = sorted(p for p in kb_dir.glob("*.md") if p.name not in SKIP_FILES)
    if not files:
        raise LoadError(f"no knowledge-base files (*.md) in {kb_dir}")
    for path in files:
        rel = f"kb/{path.name}"
        for title, slug, raw in _split_sections(path, path.read_text(encoding="utf-8")):
            sid = f"{rel}#{slug}"
            if sid in seen_sections:
                raise LoadError(f"duplicate section id {sid}")
            seen_sections.add(sid)
            body = raw.split("\n", 1)[1] if "\n" in raw else ""
            blocks = list(TOML_BLOCK.finditer(body))
            if len(blocks) > 1:
                raise LoadError(f"{sid}: at most one ```toml block per section")
            data = {}
            if blocks:
                try:
                    data = tomllib.loads(blocks[0]["body"])
                except tomllib.TOMLDecodeError as e:
                    raise LoadError(f"{sid}: the toml block does not parse: {e}") from None
            prose = TOML_BLOCK.sub("", body).strip()
            digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]
            kb.sections.append(Section(sid, rel, slug, title, prose, raw, digest, data))
            _collect(kb, sid, data)
    _validate(kb)
    return kb


def _collect(kb: KB, sid: str, data: dict) -> None:
    for name, value in data.items():
        if name == "params":
            if not isinstance(value, dict):
                raise LoadError(f"{sid}: [params] must be a table")
            for key, p in value.items():
                if not isinstance(p, dict) or "value" not in p or set(p) - PARAM_FIELDS:
                    raise LoadError(f"{sid}: param {key} must be {{ value = …, unit = \"…\", source = \"…\" }} "
                                    "with value required")
                v = p["value"]
                if isinstance(v, bool) or not isinstance(v, (int, float, str)):
                    raise LoadError(f"{sid}: param {key} value must be a number or text, got {v!r}")
                kb.params.append({
                    "key": key,
                    "value_num": float(v) if not isinstance(v, str) else None,
                    "value_text": v if isinstance(v, str) else None,
                    "unit": p.get("unit"),
                    "source": p.get("source", "assumed"),
                    "kb_ref": sid,
                })
        elif name in FIELDS:
            if not isinstance(value, list):
                raise LoadError(f"{sid}: {name} must be a list: write [[{name}]]")
            for row in value:
                kb.rows[name].append({**_check_fields(sid, name, dict(row)), "kb_ref": sid})
        else:
            raise LoadError(f"{sid}: unknown toml table {name!r}; allowed: {sorted([*FIELDS, 'params'])}")


def _validate(kb: KB) -> None:
    for table, key in KEYS.items():
        seen = set()
        for row in kb.rows[table]:
            if row[key] in seen:
                raise LoadError(f"duplicate {table} {key} {row[key]!r} ({row['kb_ref']})")
            seen.add(row[key])
    seen = set()
    for p in kb.params:
        if p["key"] in seen:
            raise LoadError(f"duplicate param {p['key']!r} ({p['kb_ref']})")
        seen.add(p["key"])
    missing = REQUIRED_PARAMS - seen
    if missing:
        raise LoadError(f"params other zones read are missing: {sorted(missing)}")
    levels = {r["id"] for r in kb.rows["urgency_levels"]}
    for item in kb.rows["items"]:
        if item["urgency_level"] not in levels:
            raise LoadError(f"item {item['sku']!r} ({item['kb_ref']}): unknown urgency level "
                            f"{item['urgency_level']!r}; known: {sorted(levels)}")
        for alias in {item["sku"].lower(), item["name"].lower(), *(a.strip().lower() for a in item.get("aliases", []))}:
            other = kb.aliases.get(alias)
            if other and other != item["sku"]:
                raise LoadError(f"alias {alias!r} is used by both {other!r} and {item['sku']!r}")
            kb.aliases[alias] = item["sku"]


# ---------------------------------------------------------------- writing

def connect(path: str | os.PathLike | None = None) -> sqlite3.Connection:
    """Same settings as the store (contracts/data/store.md): WAL, busy timeout, foreign keys."""
    path = Path(path or os.environ.get("BHL_DB_PATH") or DEFAULT_DB)
    if str(path) != ":memory:":
        if not path.is_absolute():
            path = REPO_ROOT / path
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _upsert(conn, table: str, key: str, rows: list[dict]) -> None:
    for row in rows:
        cols = list(row)
        updates = ", ".join(f"{c} = excluded.{c}" for c in cols if c != key)
        conn.execute(
            f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))}) "
            f"ON CONFLICT ({key}) DO UPDATE SET {updates}",
            [row[c] for c in cols],
        )


def _delete_missing(conn, table: str, key: str, keep: set, what: str) -> int:
    gone = [r[0] for r in conn.execute(f"SELECT {key} FROM {table}") if r[0] not in keep]
    for k in gone:
        try:
            conn.execute(f"DELETE FROM {table} WHERE {key} = ?", (k,))
        except sqlite3.IntegrityError:
            raise LoadError(f"{what} {k!r} is no longer in the knowledge base, but the store still uses it; "
                            "keep it in the files") from None
    return len(gone)


def _write(conn, kb: KB, now: str) -> dict:
    stats = {"sections": len(kb.sections), "new_versions": 0, "removed": 0}
    current = {r["id"]: r["hash"] for r in conn.execute("SELECT id, hash FROM kb_sections")}
    for s in kb.sections:
        if current.get(s.id) == s.hash:
            continue
        version = conn.execute("SELECT COALESCE(MAX(version), 0) + 1 FROM kb_section_versions WHERE section_id = ?",
                               (s.id,)).fetchone()[0]
        conn.execute("INSERT INTO kb_section_versions (section_id, version, hash, title, raw, loaded_at) "
                     "VALUES (?, ?, ?, ?, ?, ?)", (s.id, version, s.hash, s.title, s.raw, now))
        _upsert(conn, "kb_sections", "id", [{"id": s.id, "file": s.file, "slug": s.slug, "title": s.title,
                                             "text": s.text, "version": version, "hash": s.hash, "loaded_at": now}])
        stats["new_versions"] += 1

    def rows(table, convert=lambda r: r):
        out = []
        for r in kb.rows[table]:
            r = {k: v for k, v in r.items() if k != "aliases"}
            r.setdefault("source", "assumed")
            out.append(convert(r))
        return out

    as_int = lambda *names: lambda r: {**r, **{n: int(r[n]) for n in names}}  # noqa: E731
    _upsert(conn, "urgency_levels", "id", rows("urgency_levels"))
    _upsert(conn, "items", "sku", rows("items"))
    conn.execute("DELETE FROM item_aliases")
    conn.executemany("INSERT INTO item_aliases (alias, sku) VALUES (?, ?)", sorted(kb.aliases.items()))
    _upsert(conn, "kb_params", "key", kb.params)
    _upsert(conn, "drone_types", "type_id", rows("drone_types", as_int("round_trip")))
    _upsert(conn, "spool_types", "type_id", rows("spool_types", as_int("spent")))

    keys = lambda t: {r[KEYS[t]] for r in kb.rows[t]}  # noqa: E731
    stats["removed"] += _delete_missing(conn, "kb_params", "key", {p["key"] for p in kb.params}, "param")
    stats["removed"] += _delete_missing(conn, "items", "sku", keys("items"), "item")
    stats["removed"] += _delete_missing(conn, "urgency_levels", "id", keys("urgency_levels"), "urgency level")
    stats["removed"] += _delete_missing(conn, "drone_types", "type_id", keys("drone_types"), "drone type")
    stats["removed"] += _delete_missing(conn, "spool_types", "type_id", keys("spool_types"), "spool type")
    stats["removed"] += _delete_missing(conn, "kb_sections", "id", {s.id for s in kb.sections}, "section")
    conn.execute("INSERT INTO kb_fts (kb_fts) VALUES ('rebuild')")
    for t in KEYS:
        stats[t] = len(kb.rows[t])
    stats.update(params=len(kb.params), aliases=len(kb.aliases))
    return stats


def load(db: str | os.PathLike | sqlite3.Connection | None = None, kb_dir: str | os.PathLike = HERE,
         now: str | None = None) -> dict:
    """Migrate the schema and load the files in one transaction. Returns counts; raises LoadError."""
    now = now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    kb = parse(Path(kb_dir))  # validate everything before touching the database
    conn = db if isinstance(db, sqlite3.Connection) else connect(db)
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            migrations = migrate(conn, now)
            stats = _write(conn, kb, now)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        if not isinstance(db, sqlite3.Connection):
            conn.close()
    return {"migrations": migrations, **stats}


def search(conn: sqlite3.Connection, words: str, limit: int = 5) -> list[sqlite3.Row]:
    """search_kb: sections that contain all the words, best first. Each word is quoted, so no FTS syntax errors."""
    terms = [w for w in re.findall(r"\w+", words.lower())]
    if not terms:
        return []
    query = " ".join('"' + t.replace('"', '""') + '"' for t in terms)
    return conn.execute(
        """SELECT s.id, s.title, s.version, snippet(kb_fts, 1, '[', ']', '…', 12) AS hit
           FROM kb_fts JOIN kb_sections s ON s.rowid = kb_fts.rowid
           WHERE kb_fts MATCH ? ORDER BY rank LIMIT ?""",
        (query, limit),
    ).fetchall()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Load data/kb/*.md into the shared SQLite file.")
    ap.add_argument("--db", help=f"database file (default: $BHL_DB_PATH or {DEFAULT_DB}, from the repo root)")
    ap.add_argument("--kb-dir", default=str(HERE), help="folder with the knowledge-base files")
    args = ap.parse_args(argv)
    try:
        s = load(args.db, args.kb_dir)
    except LoadError as e:
        print(f"load_kb: nothing changed: {e}", file=sys.stderr)
        return 1
    print(f"load_kb: {s['sections']} sections ({s['new_versions']} new versions), {s['urgency_levels']} urgency levels, "
          f"{s['items']} items, {s['aliases']} aliases, {s['params']} params, {s['drone_types']} drone types, "
          f"{s['spool_types']} spool types; {s['removed']} rows removed; migrations applied: {s['migrations'] or 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
