"""PIN login, short sessions and role checks. Identity comes only from the session token."""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from rules import CREW
from store import Store

SESSION = timedelta(minutes=15)
LOCK = timedelta(minutes=5)
MAX_FAILS = 5


def utcnow():
    return datetime.now(timezone.utc)


def pin_hash(pin, salt):
    return hashlib.scrypt(pin.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


class AuthError(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status, self.detail = status, detail


class AuthStore(Store):
    def __init__(self, path):
        super().__init__(path)
        with self._tx() as db:
            db.execute("CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, "
                       "user_id INTEGER NOT NULL REFERENCES users(id), expires_at TEXT NOT NULL)")

    def set_pin(self, name, pin):
        if not (pin.isdigit() and len(pin) >= 6):
            raise ValueError("PIN must be at least 6 digits")
        salt = secrets.token_hex(16)
        with self._tx() as db:
            row = db.execute("SELECT id FROM users WHERE name=?", (name,)).fetchone()
            if not row:
                raise ValueError("Unknown account")
            db.execute("UPDATE users SET pin_hash=?, salt=?, failed=0, locked_until=NULL WHERE id=?",
                       (pin_hash(pin, salt), salt, row[0]))
            db.execute("DELETE FROM sessions WHERE user_id=?", (row[0],))
            self._log(db, "setup", row[0], "pin_set")

    def _log(self, db, actor, actor_id, action):
        pid, session = self._load(db)
        state = session.get("state", "IDLE")
        self._event(db, pid, actor, action, None, state, state, actor_id)

    def login(self, name, pin):
        error = token = None
        with self._tx() as db:
            row = db.execute("SELECT id, name, role, pin_hash, salt, failed, locked_until "
                             "FROM users WHERE name=?", (name,)).fetchone()
            if not row or not row[3]:
                self._log(db, "anonymous", None, "login_failed")
                error = AuthError(401, "Wrong name or PIN.")
            else:
                uid, name, role, stored, salt, failed, locked = row
                if locked and datetime.fromisoformat(locked) > utcnow():
                    self._log(db, name, uid, "login_locked")
                    error = AuthError(429, "Account locked. Try again later.")
                elif not hmac.compare_digest(pin_hash(pin, salt), stored):
                    failed += 1
                    until = (utcnow() + LOCK).isoformat() if failed >= MAX_FAILS else None
                    db.execute("UPDATE users SET failed=?, locked_until=? WHERE id=?",
                               (0 if until else failed, until, uid))
                    self._log(db, name, uid, "login_failed")
                    error = AuthError(401, "Wrong name or PIN.")
                else:
                    token = secrets.token_urlsafe(32)
                    db.execute("UPDATE users SET failed=0, locked_until=NULL WHERE id=?", (uid,))
                    db.execute("INSERT INTO sessions VALUES(?,?,?)",
                               (digest(token), uid, (utcnow() + SESSION).isoformat()))
                    self._log(db, name, uid, "login_success")
        if error:
            raise error
        return {"token": token, "name": name, "role": role, "expires_in": int(SESSION.total_seconds())}

    def _check(self, db, token, roles):
        """Return (user, error). The caller raises after commit so the refusal stays logged."""
        row = db.execute("SELECT u.id, u.name, u.role, s.expires_at FROM sessions s "
                         "JOIN users u ON u.id=s.user_id WHERE s.token_hash=?", (digest(token),)).fetchone()
        if not row:
            self._log(db, "anonymous", None, "unauthenticated")
            return None, AuthError(401, "Please log in.")
        uid, name, role, expires = row
        if datetime.fromisoformat(expires) <= utcnow():
            self._log(db, name, uid, "session_expired")
            return None, AuthError(401, "Session expired. Log in again.")
        if role not in roles:
            self._log(db, name, uid, "denied")
            return None, AuthError(403, "Your role cannot do this.")
        return (uid, name, role), None

    def _run(self, token, roles, work):
        result = None
        with self._tx() as db:
            user, error = self._check(db, token, roles)
            if user:
                result = work(db, *user)
        if error:
            raise error
        return result

    def user(self, token, roles):
        # Successful reads are not logged: the operator page polls every 2 s.
        return self._run(token, roles, lambda db, *user: user)

    def logout(self, token):
        def work(db, uid, name, role):
            db.execute("DELETE FROM sessions WHERE token_hash=?", (digest(token),))
            self._log(db, name, uid, "logout")
        self._run(token, ("lineman", "operator", "crew"), work)

    def note_as(self, token, action):
        self._run(token, ("lineman", "crew"), lambda db, uid, name, role: self._log(db, name, uid, action))

    def voice_as(self, token, heard, gate=None):
        def work(db, uid, name, role):
            def allow(pid, before, cleared, after):
                named = {n for n, aliases in CREW.items() if any(a in heard.lower() for a in aliases)}
                added = [n for n in after.get("cleared", []) if n not in cleared]
                state = after.get("state", "IDLE")
                if role == "crew":
                    if named - {name}:
                        return False
                    if added:
                        return added == [name]
                    return state == before
                if added or (before == "RETURNING" and named):
                    return False
                if before in ("IDLE", "RETURNED"):
                    return True
                holder = db.execute("SELECT holder_id FROM permits WHERE id=?", (pid,)).fetchone()[0]
                return holder == uid

            # a new permit's holder is Demo Lineman, the only lineman account
            return self._voice(db, heard, name, uid, allow, gate)

        reply, state = self._run(token, ("lineman", "crew"), work)
        if reply is None:
            raise AuthError(403, "You are not allowed to make that change.")
        return reply, state

    def clear_as(self, token):
        def work(db, uid, name, role):
            state = self._load(db)[1].get("state", "IDLE")
            if state != "RETURNING":
                self._log(db, name, uid, "blocked")
                return None, state
            return self._voice(db, f"{name} clear", name, uid)

        reply, state = self._run(token, ("crew",), work)
        if reply is None:
            raise AuthError(409, "No LC return is waiting for confirmation.")
        return reply, state

    def crew_status_as(self, token):
        """Return only the authenticated crew member's own status for the latest permit."""
        def work(db, uid, name, role):
            row = db.execute(
                "SELECT p.id, p.state, c.cleared_at FROM permits p "
                "JOIN permit_crew c ON c.permit_id=p.id AND c.user_id=? "
                "ORDER BY p.id DESC LIMIT 1", (uid,)
            ).fetchone()
            if not row:
                return {"permit_id": None, "state": "IDLE", "name": name,
                        "confirmation_required": False, "confirmed": False, "confirmed_at": None}
            pid, state, cleared_at = row
            required = state == "RETURNING"
            return {"permit_id": pid, "state": state, "name": name,
                    "confirmation_required": required, "confirmed": cleared_at is not None,
                    "confirmed_at": cleared_at}
        return self._run(token, ("crew",), work)

    def decide_as(self, token, action):
        return self._run(token, ("operator",),
                         lambda db, uid, name, role: self._decide(db, action, name, uid))

    def dashboard_as(self, token):
        """Read-only operator dashboard data; never mutates permit or audit state."""
        def work(db, uid, name, role):
            permit = db.execute(
                "SELECT p.id, p.feeder_id, f.name, p.section, p.state, u.name, p.created_at, p.updated_at "
                "FROM permits p JOIN feeders f ON f.id=p.feeder_id "
                "JOIN users u ON u.id=p.holder_id ORDER BY p.id DESC LIMIT 1"
            ).fetchone()
            if not permit:
                return {"permit": None, "crew": [], "audit": []}
            pid, feeder_id, feeder_name, section, state, holder, created, updated = permit
            crew_rows = db.execute("SELECT u.name, c.cleared_at FROM permit_crew c JOIN users u ON u.id=c.user_id WHERE c.permit_id=? ORDER BY u.name", (pid,)).fetchall()
            audit_rows = db.execute("SELECT actor, action, from_state, to_state, created_at FROM events WHERE permit_id=? ORDER BY id DESC LIMIT 20", (pid,)).fetchall()
            return {"permit": {"id": pid, "feeder_id": feeder_id, "feeder_name": feeder_name, "section": section, "state": state, "holder": holder, "created_at": created, "updated_at": updated},
                    "crew": [{"name": n, "cleared": stamp is not None, "cleared_at": stamp} for n, stamp in crew_rows],
                    "audit": [{"actor": actor, "action": action, "from_state": before, "to_state": after, "created_at": stamp} for actor, action, before, after, stamp in audit_rows]}
        return self._run(token, ("operator",), work)
