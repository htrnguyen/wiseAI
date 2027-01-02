"""SQLite storage. One connection, used from the event loop thread; every call is short."""

import json
import secrets
import sqlite3
import threading
import time
from typing import Any

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS folders (
  id TEXT PRIMARY KEY, path TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
  pinned INTEGER NOT NULL DEFAULT 0, last_used_at REAL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS assets (
  id TEXT PRIMARY KEY, path TEXT NOT NULL, kind TEXT NOT NULL, width INTEGER, height INTEGER,
  has_alpha INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, meta TEXT);
CREATE INDEX IF NOT EXISTS assets_path ON assets(path);
CREATE TABLE IF NOT EXISTS workflows (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, graph TEXT NOT NULL, folder TEXT,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, workflow_id TEXT, name TEXT NOT NULL, graph TEXT NOT NULL,
  folder TEXT NOT NULL, status TEXT NOT NULL, total INTEGER NOT NULL DEFAULT 0, done INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL, started_at REAL, finished_at REAL, error TEXT);
CREATE TABLE IF NOT EXISTS run_nodes (
  run_id TEXT NOT NULL, node_id TEXT NOT NULL, status TEXT NOT NULL, progress REAL NOT NULL DEFAULT 0,
  step INTEGER NOT NULL DEFAULT 0, steps INTEGER NOT NULL DEFAULT 0, outputs TEXT NOT NULL DEFAULT '[]',
  error TEXT, result TEXT, started_at REAL, finished_at REAL, PRIMARY KEY (run_id, node_id));
CREATE TABLE IF NOT EXISTS trash (
  id TEXT PRIMARY KEY, original_path TEXT NOT NULL, trash_path TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS video_projects (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, ratio TEXT NOT NULL DEFAULT '16:9',
  folder TEXT, timeline_json TEXT NOT NULL DEFAULT '[]', export_path TEXT,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS prompt_sources (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, url TEXT NOT NULL DEFAULT '',
  config_json TEXT NOT NULL DEFAULT '{}', enabled INTEGER NOT NULL DEFAULT 1,
  last_synced_at REAL, last_error TEXT, item_count INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS prompt_templates (
  id TEXT PRIMARY KEY, source_id TEXT NOT NULL, title TEXT NOT NULL, prompt TEXT NOT NULL,
  negative TEXT NOT NULL DEFAULT '', category TEXT NOT NULL DEFAULT 'general',
  tags_json TEXT NOT NULL DEFAULT '[]', aspect TEXT NOT NULL DEFAULT 'auto',
  preview_url TEXT NOT NULL DEFAULT '', model_hint TEXT NOT NULL DEFAULT '',
  media_type TEXT NOT NULL DEFAULT 'image', media_url TEXT NOT NULL DEFAULT '',
  topic TEXT NOT NULL DEFAULT '', external_url TEXT NOT NULL DEFAULT '',
  favorite INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS prompt_templates_source ON prompt_templates(source_id, favorite, updated_at DESC);
CREATE TABLE IF NOT EXISTS thread_captions (
  thread_id TEXT PRIMARY KEY, platform TEXT NOT NULL DEFAULT 'facebook',
  tone TEXT NOT NULL DEFAULT 'tự nhiên', length TEXT NOT NULL DEFAULT 'medium',
  goal TEXT NOT NULL DEFAULT '', caption TEXT NOT NULL DEFAULT '',
  variants_json TEXT NOT NULL DEFAULT '[]', updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS video_jobs (
  id TEXT PRIMARY KEY, project_id TEXT, mode TEXT NOT NULL DEFAULT 'text',
  camera_motion TEXT NOT NULL DEFAULT '', favorite INTEGER NOT NULL DEFAULT 0,
  source_job_id TEXT, remote_job_id TEXT, provider_base TEXT NOT NULL DEFAULT '',
  model TEXT NOT NULL DEFAULT '', prompt TEXT NOT NULL DEFAULT '',
  ratio TEXT NOT NULL DEFAULT '16:9', duration INTEGER NOT NULL DEFAULT 8,
  assets TEXT NOT NULL DEFAULT '[]', status TEXT NOT NULL DEFAULT 'queued',
  remote_status TEXT NOT NULL DEFAULT 'queued', progress REAL NOT NULL DEFAULT 0.0,
  remote_video_url TEXT, video_path TEXT, thumb_path TEXT, folder TEXT, error TEXT,
  created_at REAL NOT NULL, updated_at REAL NOT NULL, finished_at REAL);
CREATE INDEX IF NOT EXISTS video_jobs_created ON video_jobs(created_at DESC);
"""

_conn: sqlite3.Connection | None = None
_lock = threading.Lock()


def new_id() -> str:
    return secrets.token_urlsafe(9)


def init() -> None:
    global _conn
    config.APP_DIR.mkdir(parents=True, exist_ok=True)
    _conn = sqlite3.connect(config.DB_PATH, check_same_thread=False, isolation_level=None)
    _conn.row_factory = sqlite3.Row
    _conn.execute("PRAGMA journal_mode=WAL")
    _conn.execute("PRAGMA synchronous=NORMAL")
    _conn.execute("PRAGMA temp_store=MEMORY")
    _conn.execute("PRAGMA busy_timeout=5000")
    _conn.execute("PRAGMA foreign_keys=ON")
    _conn.executescript(SCHEMA)
    # Safe migration for databases that previously dropped runs.workflow_id.
    run_columns = {row["name"] for row in _conn.execute("PRAGMA table_info(runs)")}
    if "workflow_id" not in run_columns:
        _conn.execute("ALTER TABLE runs ADD COLUMN workflow_id TEXT")
    _conn.execute("CREATE INDEX IF NOT EXISTS runs_workflow ON runs(workflow_id, created_at)")
    node_columns = {row["name"] for row in _conn.execute("PRAGMA table_info(run_nodes)")}
    if "result" not in node_columns:
        _conn.execute("ALTER TABLE run_nodes ADD COLUMN result TEXT")
    vj_columns = {row["name"] for row in _conn.execute("PRAGMA table_info(video_jobs)")}
    for col, ddl in (
        ("project_id", "TEXT"),
        ("mode", "TEXT NOT NULL DEFAULT 'text'"),
        ("camera_motion", "TEXT NOT NULL DEFAULT ''"),
        ("favorite", "INTEGER NOT NULL DEFAULT 0"),
        ("source_job_id", "TEXT"),
    ):
        if col not in vj_columns:
            _conn.execute(f"ALTER TABLE video_jobs ADD COLUMN {col} {ddl}")
    _conn.execute("CREATE INDEX IF NOT EXISTS video_jobs_project ON video_jobs(project_id, created_at DESC)")
    pt_columns = {row["name"] for row in _conn.execute("PRAGMA table_info(prompt_templates)")}
    for col, ddl in (
        ("media_type", "TEXT NOT NULL DEFAULT 'image'"),
        ("media_url", "TEXT NOT NULL DEFAULT ''"),
        ("topic", "TEXT NOT NULL DEFAULT ''"),
        ("external_url", "TEXT NOT NULL DEFAULT ''"),
    ):
        if col not in pt_columns:
            _conn.execute(f"ALTER TABLE prompt_templates ADD COLUMN {col} {ddl}")
    _conn.execute(
        "CREATE INDEX IF NOT EXISTS prompt_templates_visual ON prompt_templates(media_type, category, topic, favorite, updated_at DESC)"
    )


def execute(sql: str, params: tuple | dict = ()) -> sqlite3.Cursor:
    if _conn is None:
        raise RuntimeError("db.init() not called")
    with _lock:
        return _conn.execute(sql, params)


def one(sql: str, params: tuple | dict = ()) -> dict[str, Any] | None:
    row = execute(sql, params).fetchone()
    return dict(row) if row else None


def all_rows(sql: str, params: tuple | dict = ()) -> list[dict[str, Any]]:
    return [dict(r) for r in execute(sql, params).fetchall()]


# ---------- settings ----------
def get_setting(key: str, default: Any = None) -> Any:
    row = one("SELECT value FROM settings WHERE key = ?", (key,))
    return json.loads(row["value"]) if row else default


def set_setting(key: str, value: Any) -> None:
    execute("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, json.dumps(value)))


# ---------- folders ----------
def upsert_folder(path: str, name: str, pinned: bool | None = None, touch: bool = False) -> dict[str, Any]:
    now = time.time()
    row = one("SELECT * FROM folders WHERE path = ?", (path,))
    if row is None:
        execute(
            "INSERT INTO folders(id, path, name, pinned, last_used_at, created_at) VALUES(?, ?, ?, ?, ?, ?)",
            (new_id(), path, name, int(bool(pinned)), now, now),
        )
    else:
        if pinned is not None:
            execute("UPDATE folders SET pinned = ? WHERE id = ?", (int(pinned), row["id"]))
        if touch:
            execute("UPDATE folders SET last_used_at = ? WHERE id = ?", (now, row["id"]))
    return one("SELECT * FROM folders WHERE path = ?", (path,))  # type: ignore[return-value]


# ---------- assets ----------
def insert_asset(path: str, kind: str, width: int, height: int, has_alpha: bool, meta: dict | None = None) -> dict[str, Any]:
    asset_id = new_id()
    execute(
        "INSERT INTO assets(id, path, kind, width, height, has_alpha, created_at, meta) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
        (asset_id, path, kind, width, height, int(has_alpha), time.time(), json.dumps(meta or {})),
    )
    return get_asset(asset_id)  # type: ignore[return-value]


def get_asset(asset_id: str) -> dict[str, Any] | None:
    row = one("SELECT * FROM assets WHERE id = ?", (asset_id,))
    if row:
        row["meta"] = json.loads(row["meta"] or "{}")
    return row


def find_upload(sha256: str) -> dict[str, Any] | None:
    """The newest upload with exactly these bytes, so the same picture isn't stored twice."""
    row = one(
        "SELECT id FROM assets WHERE kind = 'upload' AND json_extract(meta, '$.sha256') = ? ORDER BY created_at DESC LIMIT 1", (sha256,)
    )
    return get_asset(row["id"]) if row else None


def assets_by_ids(ids: list[str]) -> dict[str, dict[str, Any]]:
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    rows = all_rows(f"SELECT * FROM assets WHERE id IN ({marks})", tuple(ids))
    for r in rows:
        r["meta"] = json.loads(r["meta"] or "{}")
    return {r["id"]: r for r in rows}


# ---------- Google Flow video projects ----------
def _decode_video_project(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    raw_tl = row.pop("timeline_json", "[]") or "[]"
    try:
        parsed_tl = json.loads(raw_tl)
        row["timeline"] = [str(x) for x in parsed_tl if isinstance(x, str)] if isinstance(parsed_tl, list) else []
    except ValueError:
        row["timeline"] = []
    return row


def list_video_projects() -> list[dict[str, Any]]:
    rows = all_rows("SELECT * FROM video_projects ORDER BY updated_at DESC")
    return [decoded for r in rows if (decoded := _decode_video_project(r)) is not None]


def get_video_project(project_id: str) -> dict[str, Any] | None:
    return _decode_video_project(one("SELECT * FROM video_projects WHERE id = ?", (project_id,)))


def insert_video_project(
    *,
    name: str,
    ratio: str = "16:9",
    folder: str | None = None,
    timeline: list[str] | None = None,
    project_id: str | None = None,
) -> dict[str, Any]:
    pid = project_id or new_id()
    now = time.time()
    execute(
        """INSERT INTO video_projects(id, name, ratio, folder, timeline_json, export_path, created_at, updated_at)
           VALUES(?, ?, ?, ?, ?, NULL, ?, ?)""",
        (pid, name.strip()[:120] or "Untitled Video", ratio, folder, json.dumps(timeline or []), now, now),
    )
    return get_video_project(pid)  # type: ignore[return-value]


def update_video_project(project_id: str, **fields: Any) -> dict[str, Any] | None:
    allowed = {"name", "ratio", "folder", "timeline", "export_path"}
    sets: list[str] = []
    params: list[Any] = []
    for key, value in fields.items():
        if key not in allowed:
            continue
        if key == "timeline":
            sets.append("timeline_json = ?")
            params.append(json.dumps([str(x) for x in (value or []) if isinstance(x, str)]))
        else:
            sets.append(f"{key} = ?")
            params.append(value)
    if not sets:
        return get_video_project(project_id)
    sets.append("updated_at = ?")
    params.append(time.time())
    params.append(project_id)
    execute(f"UPDATE video_projects SET {', '.join(sets)} WHERE id = ?", tuple(params))
    return get_video_project(project_id)


def delete_video_project(project_id: str) -> None:
    execute("DELETE FROM video_projects WHERE id = ?", (project_id,))


# ---------- AI video generation jobs ----------
def _decode_video_job(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    row["assets"] = json.loads(row.get("assets") or "[]")
    row["progress"] = float(row.get("progress") or 0.0)
    row["duration"] = int(row.get("duration") or 8)
    row["mode"] = row.get("mode") or "text"
    row["camera_motion"] = row.get("camera_motion") or ""
    row["favorite"] = bool(row.get("favorite"))
    return row


def list_video_jobs(limit: int = 80, project_id: str | None = None) -> list[dict[str, Any]]:
    capped = max(1, min(limit, 200))
    if project_id:
        rows = all_rows("SELECT * FROM video_jobs WHERE project_id = ? ORDER BY created_at DESC LIMIT ?", (project_id, capped))
    else:
        rows = all_rows("SELECT * FROM video_jobs ORDER BY created_at DESC LIMIT ?", (capped,))
    return [decoded for r in rows if (decoded := _decode_video_job(r)) is not None]


def get_video_job(job_id: str) -> dict[str, Any] | None:
    return _decode_video_job(one("SELECT * FROM video_jobs WHERE id = ?", (job_id,)))


def insert_video_job(
    *,
    project_id: str | None = None,
    mode: str = "text",
    camera_motion: str = "",
    favorite: bool = False,
    source_job_id: str | None = None,
    remote_job_id: str | None = None,
    provider_base: str = "",
    model: str = "",
    prompt: str = "",
    ratio: str = "16:9",
    duration: int = 8,
    assets: list[str] | None = None,
    status: str = "queued",
    remote_status: str = "queued",
    progress: float = 0.0,
    remote_video_url: str | None = None,
    folder: str | None = None,
    error: str | None = None,
    job_id: str | None = None,
) -> dict[str, Any]:
    jid = job_id or new_id()
    now = time.time()
    execute(
        """INSERT INTO video_jobs(
            id, project_id, mode, camera_motion, favorite, source_job_id,
            remote_job_id, provider_base, model, prompt, ratio, duration, assets,
            status, remote_status, progress, remote_video_url, video_path, thumb_path,
            folder, error, created_at, updated_at, finished_at
        ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?, ?, ?, NULL)""",
        (
            jid,
            project_id,
            mode,
            camera_motion,
            int(bool(favorite)),
            source_job_id,
            remote_job_id,
            provider_base,
            model,
            prompt,
            ratio,
            int(duration),
            json.dumps(assets or []),
            status,
            remote_status,
            float(progress),
            remote_video_url,
            folder,
            error,
            now,
            now,
        ),
    )
    return get_video_job(jid)  # type: ignore[return-value]


def update_video_job(job_id: str, **fields: Any) -> dict[str, Any] | None:
    allowed = {
        "project_id",
        "mode",
        "camera_motion",
        "favorite",
        "source_job_id",
        "remote_job_id",
        "provider_base",
        "model",
        "prompt",
        "ratio",
        "duration",
        "assets",
        "status",
        "remote_status",
        "progress",
        "remote_video_url",
        "video_path",
        "thumb_path",
        "folder",
        "error",
        "finished_at",
    }
    sets: list[str] = []
    params: list[Any] = []
    for key, value in fields.items():
        if key not in allowed:
            continue
        if key == "assets":
            sets.append("assets = ?")
            params.append(json.dumps(value))
        elif key == "favorite":
            sets.append("favorite = ?")
            params.append(int(bool(value)))
        else:
            sets.append(f"{key} = ?")
            params.append(value)
    if not sets:
        return get_video_job(job_id)
    sets.append("updated_at = ?")
    params.append(time.time())
    params.append(job_id)
    execute(f"UPDATE video_jobs SET {', '.join(sets)} WHERE id = ?", tuple(params))
    return get_video_job(job_id)


def delete_video_job(job_id: str) -> None:
    execute("DELETE FROM video_jobs WHERE id = ?", (job_id,))


def recover_video_jobs() -> list[str]:
    """Fail orphan in-flight jobs without remote_job_id; return resumable remote job IDs."""
    if _conn is None:
        raise RuntimeError("db.init() not called")
    with _lock:
        _conn.execute(
            """UPDATE video_jobs
               SET status = 'failed', error = 'Interrupted by an app restart', updated_at = ?, finished_at = ?
               WHERE status IN ('queued', 'running') AND (remote_job_id IS NULL OR remote_job_id = '')""",
            (time.time(), time.time()),
        )
        rows = _conn.execute(
            "SELECT id FROM video_jobs WHERE status IN ('queued', 'running') AND remote_job_id IS NOT NULL AND remote_job_id != ''"
        ).fetchall()
        _conn.commit()
        return [str(r["id"]) for r in rows]
