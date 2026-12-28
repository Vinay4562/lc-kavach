"""SQLite state and append-only audit log. rules.py still makes every decision."""
import logging
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from rules import (
    CANCEL, CREW, FEEDERS, blocked_reason_code, classify_personality,
    classify_status_query, decide, extract_feeder_query_target, handle,
    is_line_charge_question, veto_reply, words,
)
import personality

IST = timezone(timedelta(hours=5, minutes=30))

LIVE = ("READBACK", "APPROVAL", "ACTIVE", "RETURNING", "RETURNED")
SCHEMA = """
CREATE TABLE IF NOT EXISTS feeders(id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, role TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS permits(id INTEGER PRIMARY KEY, feeder_id INTEGER NOT NULL REFERENCES feeders(id),
  section INTEGER NOT NULL, state TEXT NOT NULL, holder_id INTEGER NOT NULL REFERENCES users(id),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS permit_crew(permit_id INTEGER NOT NULL REFERENCES permits(id),
  user_id INTEGER NOT NULL REFERENCES users(id), cleared_at TEXT, PRIMARY KEY(permit_id, user_id));
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, permit_id INTEGER REFERENCES permits(id),
  actor TEXT NOT NULL, action TEXT NOT NULL, transcript TEXT, from_state TEXT NOT NULL,
  to_state TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS app_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
  BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
  BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
"""


def now():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path):
        self.path = str(path)
        parent = Path(self.path).parent
        if str(parent) not in ("", "."):
            parent.mkdir(parents=True, exist_ok=True)
        self.personality = personality.PersonalityTracker()
        db = self._connect()
        try:
            db.executescript(SCHEMA)
            for table, column in (("events", "actor_id INTEGER"), ("events", "detail TEXT"), ("users", "pin_hash TEXT"),
                                  ("users", "salt TEXT"), ("users", "failed INTEGER NOT NULL DEFAULT 0"),
                                  ("users", "locked_until TEXT")):
                have = [r[1] for r in db.execute(f"PRAGMA table_info({table})")]
                if column.split()[0] not in have:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN {column}")
        finally:
            db.close()
        with self._tx() as db:  # synthetic data only; never wipes permits or audit history
            stamp = now()
            db.execute("INSERT OR IGNORE INTO app_meta(key, value) VALUES('first_initialized_at', ?)", (stamp,))
            cur_boots = db.execute("SELECT value FROM app_meta WHERE key='boot_count'").fetchone()
            next_boots = int(cur_boots[0]) + 1 if cur_boots and cur_boots[0].isdigit() else 1
            db.execute("INSERT OR REPLACE INTO app_meta(key, value) VALUES('boot_count', ?)", (str(next_boots),))
            db.execute("INSERT OR REPLACE INTO app_meta(key, value) VALUES('last_boot_at', ?)", (stamp,))
            db.executemany("INSERT OR IGNORE INTO feeders VALUES(?,?)",
                           [(i, names[0]) for i, names in FEEDERS.items()])
            people = [("Demo Lineman", "lineman"), ("Demo Operator", "operator")]
            people += [(name, "crew") for name in CREW]
            db.executemany("INSERT OR IGNORE INTO users(name, role) VALUES(?,?)", people)
        st = self.storage_status()
        if st["ephemeral"]:
            logging.getLogger("lckavach").warning(
                "Ephemeral cloud SQLite storage active: permits/alerts reset on restart or redeploy unless LC_DB points to persistent disk."
            )

    def storage_status(self, db=None):
        """Return safe persistence metadata (never exposes server filesystem paths)."""
        persistent_flag = os.getenv("LC_PERSISTENT_DB", "").strip().lower() in {"1", "true", "on", "yes"}
        norm_path = self.path.replace("\\", "/")
        looks_mounted = norm_path.startswith(("/var/data/", "/data/", "/mnt/"))
        on_render = os.getenv("RENDER", "").strip().lower() in {"1", "true", "on", "yes"}
        if persistent_flag or looks_mounted:
            mode = "persistent"
        elif on_render:
            mode = "ephemeral_cloud"
        else:
            mode = "local_disk"
        close_after = db is None
        conn = db or self._connect()
        try:
            rows = dict(conn.execute(
                "SELECT key, value FROM app_meta WHERE key IN ('first_initialized_at','boot_count','last_boot_at','last_demo_reset_at')"
            ).fetchall())
        except sqlite3.Error:
            rows = {}
        finally:
            if close_after:
                conn.close()
        ephemeral = mode == "ephemeral_cloud"
        return {
            "mode": mode,
            "ephemeral": ephemeral,
            "initialized_at": rows.get("first_initialized_at"),
            "boot_count": int(rows["boot_count"]) if rows.get("boot_count", "").isdigit() else 1,
            "last_boot_at": rows.get("last_boot_at"),
            "last_demo_reset_at": rows.get("last_demo_reset_at"),
            "warning": (
                "Cloud free-tier storage is temporary — demo permits and alerts reset on restart or redeploy. Confirm status with the operator and follow official procedure."
                if ephemeral else None
            ),
        }

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        db.execute("PRAGMA busy_timeout=5000")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA recursive_triggers=ON")  # stops REPLACE bypassing the delete trigger
        return db

    @contextmanager
    def _tx(self):
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")  # one writer at a time
            yield db
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    def _load(self, db):
        row = db.execute("SELECT id, feeder_id, section, state FROM permits ORDER BY id DESC LIMIT 1").fetchone()
        if not row or row[3] not in LIVE:
            return None, {}
        pid, feeder, section, state = row
        session = {"state": state, "feeder": feeder, "section": section}
        if state in ("RETURNING", "RETURNED"):
            session["cleared"] = [n for (n,) in db.execute(
                "SELECT u.name FROM permit_crew c JOIN users u ON u.id=c.user_id "
                "WHERE c.permit_id=? AND c.cleared_at IS NOT NULL ORDER BY c.cleared_at", (pid,))]
        return pid, session

    def _event(self, db, pid, actor, action, transcript, before, after, actor_id=None, detail=None):
        db.execute("INSERT INTO events(permit_id, actor, action, transcript, from_state, to_state, created_at, actor_id, detail) "
                   "VALUES(?,?,?,?,?,?,?,?,?)", (pid, actor, action, transcript, before, after, now(), actor_id, detail))

    def _detail(self, db, detail):
        """Extra audit data as its own event, because events can never be updated."""
        pid, session = self._load(db)
        state = session.get("state", "IDLE")
        db.execute("INSERT INTO events(permit_id, actor, action, from_state, to_state, created_at, detail) "
                   "VALUES(?,'sarvam-105b','extraction',?,?,?,?)", (pid, state, state, now(), detail))

    def _prism_detail(self, db, detail):
        """Record advisory Prism check metadata as an append-only audit row (no transcript)."""
        pid, session = self._load(db)
        state = session.get("state", "IDLE")
        db.execute("INSERT INTO events(permit_id, actor, action, from_state, to_state, created_at, detail) "
                   "VALUES(?,'sarvam-prism','prism_check',?,?,?,?)", (pid, state, state, now(), detail))

    def _set_state(self, db, pid, state):
        db.execute("UPDATE permits SET state=?, updated_at=? WHERE id=?", (state, now(), pid))

    def status(self):
        db = self._connect()
        try:
            return {"state": "IDLE", **self._load(db)[1]}
        finally:
            db.close()

    def note(self, action, transcript=None):
        """Log an attempt that never reached the rules."""
        with self._tx() as db:
            pid, session = self._load(db)
            state = session.get("state", "IDLE")
            self._event(db, pid, "Demo Lineman", action, transcript, state, state)

    def voice(self, heard):
        """Internal core with no authorization. The web app uses AuthStore."""
        with self._tx() as db:
            return self._voice(db, heard)

    def _voice(self, db, heard, actor="Demo Lineman", actor_id=None, allow=None, gate=None, language_code="te-IN"):
            pid, session = self._load(db)
            before = session.get("state", "IDLE")
            cleared = list(session.get("cleared", []))
            roster = [n for (n,) in db.execute("SELECT u.name FROM permit_crew c JOIN users u ON u.id=c.user_id WHERE c.permit_id=? ORDER BY u.name", (pid,)).fetchall()] if pid is not None else list(CREW)
            user_key = f"u:{actor_id}" if actor_id is not None else actor
            viewer_role = "lineman"
            if actor_id is not None:
                r_row = db.execute("SELECT role FROM users WHERE id=?", (actor_id,)).fetchone()
                if r_row:
                    viewer_role = r_row[0]
            sq_kind = classify_status_query(heard, before, roster)
            if sq_kind is not None:
                def _fmt_ist(ts):
                    if not ts:
                        return None
                    try:
                        return datetime.fromisoformat(ts).astimezone(IST).strftime("%d %b %Y, %I:%M %p IST")
                    except Exception:
                        return ts
                permit_info = None
                if sq_kind == "feeder_status":
                    f_rows_raw = db.execute(
                        "SELECT f.id, f.name, p.id, p.section, p.state, p.updated_at, "
                        "(SELECT COUNT(*) FROM permit_crew c WHERE c.permit_id=p.id), "
                        "(SELECT COUNT(*) FROM permit_crew c WHERE c.permit_id=p.id AND c.cleared_at IS NOT NULL) "
                        "FROM feeders f "
                        "LEFT JOIN permits p ON p.id=(SELECT id FROM permits WHERE feeder_id=f.id ORDER BY id DESC LIMIT 1) "
                        "ORDER BY f.id"
                    ).fetchall()
                    feeder_rows = [
                        {
                            "feeder_id": r[0],
                            "feeder_name": r[1],
                            "permit_id": r[2],
                            "section": r[3],
                            "state": r[4] or "IDLE",
                            "updated_at": _fmt_ist(r[5]),
                            "crew_total": r[6] or 0,
                            "crew_confirmed": r[7] or 0,
                        }
                        for r in f_rows_raw
                    ]
                    target_fid, unknown_fid = extract_feeder_query_target(heard)
                    permit_info = {
                        "feeder_rows": feeder_rows,
                        "target_feeder_id": target_fid,
                        "unknown_feeder_id": unknown_fid,
                        "is_line_charge_q": is_line_charge_question(heard),
                    }
                elif pid is not None:
                    p_row = db.execute(
                        "SELECT p.id, p.feeder_id, f.name, p.section, p.state, "
                        "(SELECT created_at FROM events WHERE permit_id=p.id AND action='approval' ORDER BY id DESC LIMIT 1), "
                        "(SELECT created_at FROM events WHERE permit_id=p.id AND action='returned' ORDER BY id DESC LIMIT 1) "
                        "FROM permits p JOIN feeders f ON f.id=p.feeder_id WHERE p.id=?",
                        (pid,),
                    ).fetchone()
                    if p_row:
                        pending_names = [n for n in roster if n not in cleared] if viewer_role in ("lineman", "operator") else []
                        permit_info = {
                            "id": p_row[0],
                            "feeder_id": p_row[1],
                            "feeder_name": p_row[2],
                            "section": p_row[3],
                            "state": p_row[4],
                            "approved_at": _fmt_ist(p_row[5]),
                            "returned_at": _fmt_ist(p_row[6]),
                            "cleared_count": len(cleared),
                            "total_count": len(roster),
                            "pending_names": pending_names,
                            "own_confirmed": (actor in cleared) if viewer_role == "crew" else None,
                        }
                reply = handle(
                    session, heard, roster, language_code,
                    tracker=self.personality, user_key=user_key,
                    permit_info=permit_info, viewer_role=viewer_role,
                )
                self._event(
                    db, pid, actor, "status_query", None, before, before, actor_id,
                    detail=f"kind={sq_kind}; state={before}; content=not_stored",
                )
                return reply, before
            p_kind = classify_personality(heard, roster)
            reply = handle(
                session, heard, roster, language_code,
                tracker=self.personality, user_key=user_key, viewer_role=viewer_role,
            )
            if p_kind is not None and session.get("state", "IDLE") == before and not [n for n in session.get("cleared", []) if n not in cleared]:
                self._event(
                    db, pid, actor, f"personality_{p_kind}", None, before, before, actor_id,
                    detail=f"kind={p_kind}; state={before}; content=not_stored",
                )
                return reply, before
            if allow and not allow(pid, before, cleared, session):
                self._event(db, pid, actor, "denied", heard, before, before, actor_id)
                return None, before
            detail = None
            prism_detail = None
            if gate and session.get("state") == "READBACK" and before in ("IDLE", "RETURNED"):
                gate_out = gate()
                if len(gate_out) == 3:
                    veto, detail, prism_detail = gate_out
                else:
                    veto, detail = gate_out
                if veto:
                    self._event(db, pid, actor, veto, heard, before, before, actor_id)
                    if detail:
                        self._detail(db, detail)
                    if prism_detail:
                        self._prism_detail(db, prism_detail)
                    return veto_reply(veto, heard, language_code), before
            after = session.get("state", "IDLE")
            new_cleared = [n for n in session.get("cleared", []) if n not in cleared]

            if after == "READBACK" and before in ("IDLE", "RETURNED"):
                stamp = now()
                pid = db.execute(
                    "INSERT INTO permits(feeder_id, section, state, holder_id, created_at, updated_at) "
                    "VALUES(?,?,?,(SELECT id FROM users WHERE name='Demo Lineman'),?,?)",
                    (session["feeder"], session["section"], after, stamp, stamp)).lastrowid
                has_active = any(r[1] == "active" for r in db.execute("PRAGMA table_info(users)"))
                crew_sql = (
                    "INSERT INTO permit_crew(permit_id, user_id) "
                    "SELECT ?, id FROM users WHERE name=? AND active=1"
                    if has_active else
                    "INSERT INTO permit_crew(permit_id, user_id) "
                    "SELECT ?, id FROM users WHERE name=?"
                )
                db.executemany(crew_sql, [(pid, n) for n in CREW])
                assigned_count = db.execute(
                    "SELECT COUNT(*) FROM permit_crew WHERE permit_id=?", (pid,)
                ).fetchone()[0]
                if assigned_count == 0:
                    raise sqlite3.IntegrityError("No active crew accounts available for assignment.")
                action = "request"
            elif after == before:
                duplicate = before == "RETURNING" and any(
                    n in cleared and any(a in heard.lower() for a in CREW[n]) for n in CREW)
                action = "crew_confirmed" if new_cleared else ("duplicate_confirmation" if duplicate else "blocked")
            elif after == "IDLE" and before == "RETURNED":
                action = "blocked"  # the returned permit stays as it is
            elif after == "IDLE":
                action = "cancelled" if set(words(heard)) & CANCEL else "mismatch"
                self._set_state(db, pid, action.upper())
            else:
                action = {"APPROVAL": "readback_ok", "RETURNING": "return_requested",
                          "RETURNED": "returned"}[after]
                self._set_state(db, pid, after)

            for name in new_cleared:
                db.execute("UPDATE permit_crew SET cleared_at=? WHERE permit_id=? AND "
                           "user_id=(SELECT id FROM users WHERE name=?)", (now(), pid, name))
            if action in ("request", "readback_ok", "return_requested", "crew_confirmed", "returned"):
                self.personality.on_lc_action(user_key)
            reason_detail = None
            if action == "blocked":
                cat = blocked_reason_code(action, heard, before, after, language_code)
                if cat:
                    reason_detail = f"reason={cat}"
            self._event(db, pid, actor, action, heard, before, after, actor_id, detail=reason_detail)
            if detail:
                self._detail(db, detail)
            if prism_detail:
                self._prism_detail(db, prism_detail)
            return reply, after

    def decide(self, action):
        """Internal core with no authorization. The web app uses AuthStore."""
        with self._tx() as db:
            return self._decide(db, action)

    def _decide(self, db, action, actor="Demo Operator", actor_id=None):
            pid, session = self._load(db)
            before = session.get("state", "IDLE")
            ok = action in ("approve", "reject") and decide(session, action == "approve")
            after = session.get("state", "IDLE")
            if ok:
                self._set_state(db, pid, "ACTIVE" if action == "approve" else "REJECTED")
            label = {"approve": "approval", "reject": "rejection"}.get(action)
            self._event(db, pid, actor, label if ok else "blocked_decision",
                        None if ok else action[:40], before, after, actor_id)
            return ok
