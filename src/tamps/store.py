"""Durable research records. One director per project, with fenced async completions."""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import math
import os
import shutil
import sqlite3
import tempfile
import time
import uuid
from pathlib import Path

TERMINAL = {"CONVERGED", "BLOCKED_MATHEMATICS", "BLOCKED_RUNTIME", "BASELINE_ERROR",
            "BUDGET_EXHAUSTED", "PAUSED", "STOPPED_BY_USER"}


class Busy(RuntimeError):
    pass


class Interrupted(RuntimeError):
    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status


def encoded(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def write_json(path: Path, value) -> None:
    atomic(path, (json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode())


def local_path(root: Path, rel: str) -> Path:
    target = (root / rel).resolve()
    if not rel or Path(rel).is_absolute() or ".." in Path(rel).parts or target == root or root not in target.parents:
        raise ValueError(f"Invalid artifact path {rel!r}")
    return target


def tree_hash(path: Path) -> str:
    if not path.is_dir():
        raise ValueError("Manuscript tree does not exist")
    result = hashlib.sha256()
    for item in sorted(path.rglob("*")):
        if item.is_symlink():
            raise ValueError("Symlinks are forbidden in manuscript snapshots")
        if item.is_file():
            result.update(item.relative_to(path).as_posix().encode() + b"\0")
            with item.open("rb") as stream:
                digest = hashlib.sha256()
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(block)
            result.update(digest.digest())
    return result.hexdigest()


@contextlib.contextmanager
def director_lock(root: Path):
    with (root / "director.lock").open("a+b") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Busy("Another MAIN process owns this project") from exc
        yield


SQL = """
CREATE TABLE meta (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL);
CREATE TABLE events (seq INTEGER PRIMARY KEY, at REAL, kind TEXT, detail TEXT);
CREATE TABLE tasks (key TEXT PRIMARY KEY, fingerprint TEXT, generation TEXT, state TEXT, result TEXT);
CREATE TABLE attempts (id TEXT PRIMARY KEY, key TEXT, role TEXT, started REAL, ended REAL,
    session_id TEXT UNIQUE, receipt TEXT, tokens INTEGER DEFAULT 0, cost REAL DEFAULT 0);
CREATE TABLE versions (version INTEGER PRIMARY KEY, task TEXT UNIQUE, path TEXT, digest TEXT, decision TEXT);
CREATE TABLE cycles (cycle INTEGER PRIMARY KEY, decision TEXT);
"""


class Store:
    def __init__(self, root: Path, *, create: bool = False):
        self.root = root.resolve()
        db = self.root / "state.sqlite"
        if not create and not db.is_file():
            raise ValueError(f"No TAMPS project at {self.root}")
        self.db = sqlite3.connect(db, timeout=15, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        if create:
            self.db.executescript(SQL)
        # Additive migration for projects created before durable discussion barriers.
        self.db.execute("CREATE TABLE IF NOT EXISTS round_seals (key TEXT PRIMARY KEY, members TEXT NOT NULL)")

    def close(self):
        self.db.close()

    @contextlib.contextmanager
    def tx(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    @property
    def meta(self) -> dict:
        return json.loads(self.db.execute("SELECT body FROM meta").fetchone()[0])

    def _update(self, **fields):
        data = {**self.meta, **fields}
        self.db.execute("UPDATE meta SET body=? WHERE id=1", (encoded(data),))

    def event(self, kind, **detail):
        self.db.execute("INSERT INTO events(at,kind,detail) VALUES(?,?,?)",
                        (time.time(), kind, encoded(detail)))

    def mark(self, **fields):
        with self.tx():
            self._update(**fields)
            self.event("progress", **fields)

    def initialize(self, entry):
        digest = tree_hash(self.root / "original")
        with self.tx():
            self.db.execute("INSERT INTO meta VALUES(1,?)", (encoded(dict(
                status="READY", version=0, entry=entry, cycle=0, control=None, elapsed=0.0,
                heartbeat=None, decision="Original manuscript imported", verification="Pending baseline review",
            )),))
            self.db.execute("INSERT INTO versions VALUES(0,'original','original',?,?)", (digest, "{}"))
            self.event("initialized", sha256=digest)

    def check_integrity(self):
        for row in self.db.execute("SELECT path,digest FROM versions WHERE version IN (0,?)", (self.meta["version"],)):
            if tree_hash(local_path(self.root, row["path"])) != row["digest"]:
                raise RuntimeError(f"Snapshot integrity check failed for {row['path']}")

    def start(self, resume):
        with self.tx():
            old = self.meta
            if old["status"] in {"CONVERGED", "STOPPED_BY_USER"}:
                raise ValueError(f"Project already {old['status']}")
            if old["status"] not in {"READY", "RUNNING"} and not resume:
                raise ValueError(f"Project is {old['status']}. Use resume after resolving its blocker")
            if old["status"] == "BASELINE_ERROR":
                raise ValueError("Start a new project for a corrected original manuscript")
            self.db.execute("UPDATE tasks SET state='abandoned' WHERE state='running'")
            self.db.execute("UPDATE attempts SET ended=? WHERE ended IS NULL", (time.time(),))
            self._update(status="RUNNING", control=None, report=None, heartbeat=time.time(), owner=uuid.uuid4().hex)
            self.event("resumed" if resume or old["status"] == "RUNNING" else "started")

    def control(self, action: str):
        if action not in {"PAUSED", "STOPPED_BY_USER"}:
            raise ValueError("Unknown control operation")
        with self.tx():
            old = self.meta
            if old["status"] == "STOPPED_BY_USER" or old["status"] == "CONVERGED":
                raise ValueError(f"Project already {old['status']}")
            self._update(status=action, control=action)
            self.event("control", request=action)

    def guard(self):
        meta = self.meta
        if meta["control"] or meta["status"] != "RUNNING":
            raise Interrupted(meta["control"] or meta["status"], "Director no longer owns a running project")

    def take(self, key, fingerprint, role):
        with self.tx():
            self.guard()
            old = self.db.execute("SELECT * FROM tasks WHERE key=?", (key,)).fetchone()
            if old and old["fingerprint"] != fingerprint:
                raise RuntimeError(f"Inputs changed at checkpoint {key}")
            if old and old["state"] == "done":
                return None, json.loads(old["result"])
            attempt = uuid.uuid4().hex
            self.db.execute("INSERT OR REPLACE INTO tasks VALUES(?,?,?,'running',NULL)", (key, fingerprint, attempt))
            self.db.execute("INSERT INTO attempts(id,key,role,started) VALUES(?,?,?,?)", (attempt,key,role,time.time()))
            self.event("dispatch", key=key, role=role, attempt=attempt)
            return attempt, None

    def _round_winners(self, keys):
        if len(keys) != 3 or len(set(keys)) != 3:
            raise ValueError("A discussion barrier requires three unique task keys")
        rows = self.db.execute(
            "SELECT t.key,t.state,t.generation,a.role,a.session_id,a.started,a.ended,a.receipt "
            "FROM tasks t JOIN attempts a ON a.id=t.generation WHERE t.key IN (?,?,?)", keys
        ).fetchall()
        if len(rows) != 3 or any(row["state"] != "done" for row in rows):
            return None
        if {row["role"] for row in rows} != {"A", "B", "C"}:
            raise RuntimeError("Discussion members do not cover the three research roles")
        sessions = {row["session_id"] for row in rows}
        if len(sessions) != 3 or None in sessions:
            raise RuntimeError("Discussion members lack distinct session IDs")
        starts, ends = [], []
        for row in rows:
            receipt = json.loads(row["receipt"])
            if receipt.get("backend") == "native_codex":
                start, end = receipt.get("turn_started_at"), receipt.get("turn_finished_at")
            else:
                start, end = row["started"], row["ended"]
            if not all(type(t) in (int, float) and math.isfinite(t) for t in (start, end)):
                raise RuntimeError("Discussion member lacks valid turn timing evidence")
            starts.append(start)
            ends.append(end)
        if max(starts) >= min(ends):
            return None
        return {row["key"]: row["generation"] for row in rows}

    def _record_seal(self, round_key, winners):
        prior = self.db.execute("SELECT members FROM round_seals WHERE key=?", (round_key,)).fetchone()
        if prior:
            if winners is None or json.loads(prior[0]) != winners:
                raise RuntimeError(f"Discussion barrier changed after sealing: {round_key}")
        elif winners is not None:
            self.db.execute("INSERT INTO round_seals VALUES(?,?)", (round_key, encoded(winners)))
            self.event("discussion_round_sealed", key=round_key, members=winners)
        return winners is not None

    def prepare_round(self, round_key, keys):
        """Restore a complete concurrent cohort or retire all partial canonical members."""
        with self.tx():
            self.guard()
            if self._record_seal(round_key, self._round_winners(keys)):
                return True
            old = self.db.execute(
                "SELECT key,generation FROM tasks WHERE key IN (?,?,?) AND state!='superseded'", keys
            ).fetchall()
            if old:
                self.db.execute("UPDATE tasks SET state='superseded' WHERE key IN (?,?,?)", keys)
                self.event("discussion_round_superseded", key=round_key,
                           members={row["key"]: row["generation"] for row in old})
            return False

    def seal_round(self, round_key, keys):
        with self.tx():
            self.guard()
            if not self._record_seal(round_key, self._round_winners(keys)):
                raise RuntimeError(f"The three discussion turns did not overlap in {round_key}")

    def complete(self, key, attempt, result, receipt, tokens=0, cost=0):
        with self.tx():
            self.guard()
            count = self.db.execute(
                "UPDATE tasks SET state='done',result=? WHERE key=? AND generation=? AND state='running'",
                (encoded(result), key, attempt)).rowcount
            if count != 1:
                raise RuntimeError(f"Stale response for {key}")
            self.db.execute("UPDATE attempts SET ended=?,session_id=?,receipt=?,tokens=?,cost=? WHERE id=?",
                            (time.time(), receipt.get("session_id"), encoded(receipt), tokens, cost, attempt))
            self.event("completed", key=key, attempt=attempt)

    def failed(self, key, attempt, message, receipt=None, tokens=0, cost=0):
        with self.tx():
            self.db.execute("UPDATE tasks SET state='failed' WHERE key=? AND generation=? AND state='running'",
                            (key, attempt))
            self.db.execute("UPDATE attempts SET ended=?,receipt=?,tokens=?,cost=? WHERE id=? AND ended IS NULL",
                            (time.time(), encoded({"error":message, "provider": receipt}), tokens, cost, attempt))
            self.event("failure", key=key, attempt=attempt, error=message)

    def checked_pdf(self, task, relative):
        row = self.db.execute("SELECT result FROM tasks WHERE key=? AND state='done'", (task,)).fetchone()
        if row is None:
            raise ValueError(f"Missing successful build receipt for {task}")
        build = json.loads(row[0])
        path = local_path(self.root, relative)
        if not build.get("ok") or not path.is_file():
            raise ValueError(f"Missing verified PDF at {relative}")
        if hashlib.sha256(path.read_bytes()).hexdigest() != build.get("sha256"):
            raise ValueError(f"Compiled PDF integrity check failed at {relative}")
        return path

    def accept(self, key, tree, decision):
        self.guard()
        digest = tree_hash(tree)
        if decision.get("pdf"):
            self.checked_pdf(f"{key}/compile", decision["pdf"])
        if decision.get("candidate_sha256", digest) != digest:
            raise RuntimeError("Candidate changed after independent review")
        old = self.db.execute("SELECT * FROM versions WHERE task=?", (key,)).fetchone()
        if old:
            if old["digest"] != digest or old["decision"] != encoded(decision):
                raise RuntimeError("Conflicting acceptance replay")
            return old["version"]
        rel = f"accepted/{digest}"
        dest = self.root / rel
        dest.parent.mkdir(exist_ok=True)
        if not dest.exists():
            with tempfile.TemporaryDirectory(dir=dest.parent) as stage:
                fresh = Path(stage) / "source"
                shutil.copytree(tree, fresh)
                if tree_hash(fresh) != digest:
                    raise RuntimeError("Candidate changed during acceptance")
                os.rename(fresh, dest)
        if tree_hash(dest) != digest:
            raise RuntimeError("Accepted object hash mismatch")
        with self.tx():
            self.guard()
            version = self.meta["version"] + 1
            self.db.execute("INSERT INTO versions VALUES(?,?,?,?,?)",
                            (version, key, rel, digest, encoded(decision)))
            self._update(version=version)
            self.event("accepted", version=version, sha256=digest, key=key)
        return version

    def finish_cycle(self, n, accepted, decision):
        record = {**decision, "cycle":n, "accepted":accepted}
        with self.tx():
            self.guard()
            old = self.db.execute("SELECT decision FROM cycles WHERE cycle=?", (n,)).fetchone()
            if old:
                if encoded(record) != old[0]:
                    raise RuntimeError("Conflicting cycle replay")
                return
            self.db.execute("INSERT INTO cycles VALUES(?,?)", (n, encoded(record)))
            self._update(cycle=n, decision=record)
            self.event("cycle_finished", cycle=n, accepted=accepted)

    def snapshot(self):
        folder = self.root / "checkpoints"
        folder.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as file:
            temporary = Path(file.name)
        try:
            with contextlib.closing(sqlite3.connect(temporary)) as other:
                self.db.backup(other)
                other.execute("PRAGMA journal_mode=DELETE")
            os.replace(temporary, folder / "state.sqlite")
        finally:
            temporary.unlink(missing_ok=True)

    def status(self):
        data = self.meta
        data["active_agents"] = [dict(row) for row in self.db.execute(
            "SELECT role,key,started FROM attempts WHERE ended IS NULL ORDER BY started")]
        usage = dict(self.db.execute("""
            SELECT COALESCE(SUM(tokens),0) AS tokens, COUNT(*) AS attempts,
                COALESCE(SUM(COALESCE(json_extract(receipt,'$.usage.input_tokens'),
                                      json_extract(receipt,'$.provider.usage.input_tokens'),0)),0) AS reported_input,
                COALESCE(SUM(COALESCE(json_extract(receipt,'$.usage.output_tokens'),
                                      json_extract(receipt,'$.provider.usage.output_tokens'),0)),0) AS reported_output,
                COUNT(CASE WHEN role != 'TOOL' AND ended IS NOT NULL AND tokens = 0 THEN 1 END)
                    AS attempts_without_reported_tokens
            FROM attempts
        """).fetchone())
        rates = data.get("pricing")
        usage["estimated_usd"] = None if not rates else (
            usage["reported_input"] * rates[0] + usage["reported_output"] * rates[1]) / 1e6
        usage["active_seconds"] = data["elapsed"]
        data["usage"] = usage
        return data


def restore(root: Path):
    with director_lock(root):
        snapshot = root / "checkpoints/state.sqlite"
        if not snapshot.is_file():
            raise ValueError("No checkpoint is available")
        with contextlib.closing(sqlite3.connect(f"{snapshot.as_uri()}?mode=ro", uri=True)) as src:
            if src.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("Invalid checkpoint")
            for path, digest in src.execute("SELECT path,digest FROM versions"):
                if tree_hash(local_path(root, path)) != digest:
                    raise ValueError(f"Missing or modified checkpoint artifact {path}")
            db = root / "state.sqlite"
            recovery = root / f"checkpoints/before-restore-{uuid.uuid4().hex}"
            recovery.mkdir(mode=0o700)
            # The raw triplet also preserves a corrupt DB that sqlite3 cannot open.
            for suffix in ("", "-wal", "-shm"):
                part = db.with_name(db.name + suffix)
                if part.exists():
                    shutil.copyfile(part, recovery / part.name)
            with tempfile.TemporaryDirectory(dir=root) as stage:
                fresh = Path(stage) / "restored.sqlite"
                with contextlib.closing(sqlite3.connect(fresh)) as dst:
                    src.backup(dst)
                    dst.execute("PRAGMA journal_mode=DELETE")
                for suffix in ("-wal", "-shm"):
                    db.with_name(db.name + suffix).unlink(missing_ok=True)
                os.replace(fresh, db)
        with contextlib.closing(Store(root)) as store:
            store.mark(status="PAUSED", control="PAUSED", decision="Checkpoint restored")
