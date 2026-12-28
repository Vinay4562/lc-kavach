"""PIN login, short sessions and role checks. Identity comes only from the session token."""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import demo_config
from rules import CREW
from store import Store

SESSION = timedelta(minutes=15)
LOCK = timedelta(minutes=5)
MAX_FAILS = 5


def utcnow():
    return datetime.now(timezone.utc)


def pin_hash(pin, salt):
    return hashlib.scrypt(pin.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()


_DUMMY_SALT = "00" * 16
_DUMMY_HASH = pin_hash("000000", _DUMMY_SALT)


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
            db.execute("""
                CREATE TABLE IF NOT EXISTS notifications(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id),
                    permit_id INTEGER REFERENCES permits(id),
                    kind TEXT NOT NULL,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    read_at TEXT
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS notifications_user_created "
                       "ON notifications(user_id, created_at DESC, id DESC)")
            db.execute("""
                CREATE TABLE IF NOT EXISTS operator_notes(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    author_id INTEGER NOT NULL REFERENCES users(id),
                    author_name TEXT NOT NULL,
                    permit_id INTEGER REFERENCES permits(id),
                    language_code TEXT NOT NULL,
                    note_text TEXT NOT NULL,
                    source_model TEXT,
                    created_at TEXT NOT NULL
                )
            """)
            db.execute("CREATE TRIGGER IF NOT EXISTS operator_notes_no_update "
                       "BEFORE UPDATE ON operator_notes "
                       "BEGIN SELECT RAISE(ABORT, 'operator notes are append-only'); END")
            db.execute("CREATE TRIGGER IF NOT EXISTS operator_notes_no_delete "
                       "BEFORE DELETE ON operator_notes "
                       "BEGIN SELECT RAISE(ABORT, 'operator notes are append-only'); END")
            user_columns = {row[1] for row in db.execute("PRAGMA table_info(users)")}
            if "active" not in user_columns:
                db.execute("ALTER TABLE users ADD COLUMN active INTEGER NOT NULL DEFAULT 1")
            if "is_demo" not in user_columns:
                db.execute("ALTER TABLE users ADD COLUMN is_demo INTEGER NOT NULL DEFAULT 0")
            # Mark only the canonical synthetic hackathon accounts as is_demo=1.
            marks = ",".join("?" for _ in demo_config.DEMO_NAMES)
            db.execute(f"UPDATE users SET is_demo=1 WHERE name IN ({marks})", demo_config.DEMO_NAMES)

    def _notify_users(self, db, user_ids, permit_id, kind, title, message):
        """Persist one private notification per recipient in the workflow transaction."""
        stamp = utcnow().isoformat()
        db.executemany(
            "INSERT INTO notifications(user_id, permit_id, kind, title, message, created_at) "
            "VALUES(?,?,?,?,?,?)",
            [(uid, permit_id, kind, title, message, stamp) for uid in sorted(set(user_ids))]
        )

    def _notify_roles(self, db, roles, permit_id, kind, title, message):
        marks = ",".join("?" for _ in roles)
        ids = [row[0] for row in db.execute(
            f"SELECT id FROM users WHERE role IN ({marks})", tuple(roles)
        ).fetchall()]
        self._notify_users(db, ids, permit_id, kind, title, message)

    def _notify_permit_people(self, db, permit_id, include_holder=True, include_crew=True):
        ids = []
        if include_holder:
            row = db.execute("SELECT holder_id FROM permits WHERE id=?", (permit_id,)).fetchone()
            if row:
                ids.append(row[0])
        if include_crew:
            ids.extend(row[0] for row in db.execute(
                "SELECT user_id FROM permit_crew WHERE permit_id=?", (permit_id,)
            ).fetchall())
        return ids

    def _notify_workflow_events(self, db, previous_event):
        """Route every workflow event created by one operation to its recipients."""
        events = db.execute(
            "SELECT permit_id, action FROM events WHERE id>? ORDER BY id",
            (previous_event,)
        ).fetchall()
        for pid, action in events:
            if pid is None:
                continue
            if action == "request":
                self._notify_roles(db, ("operator",), pid, "permit_request",
                                   "New LC request", f"Permit #{pid} is awaiting operator review.")
            elif action == "return_requested":
                crew_ids = self._notify_permit_people(db, pid, include_holder=False)
                self._notify_users(db, crew_ids, pid, "crew_confirmation_required",
                                   "Crew confirmation required",
                                   f"Permit #{pid} is waiting for your individual confirmation.")
            elif action == "crew_confirmed":
                self._notify_roles(db, ("operator",), pid, "crew_confirmation",
                                   "Crew confirmation recorded",
                                   f"A crew member confirmed permit #{pid}.")
                holder_ids = self._notify_permit_people(db, pid, include_holder=True, include_crew=False)
                self._notify_users(db, holder_ids, pid, "crew_confirmation",
                                   "Crew confirmation recorded",
                                   f"A crew member confirmed permit #{pid}.")
            elif action == "returned":
                recipients = self._notify_permit_people(db, pid)
                recipients.extend(row[0] for row in db.execute(
                    "SELECT id FROM users WHERE role='operator'").fetchall())
                self._notify_users(db, recipients, pid, "permit_returned",
                                   "LC return workflow completed",
                                   f"All required crew confirmations were recorded for permit #{pid}.")

    def notifications_as(self, token, limit=50):
        limit = max(1, min(int(limit), 100))
        def work(db, uid, name, role):
            rows = db.execute(
                "SELECT id, permit_id, kind, title, message, created_at, read_at "
                "FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT ?", (uid, limit)
            ).fetchall()
            unread = db.execute(
                "SELECT COUNT(*) FROM notifications WHERE user_id=? AND read_at IS NULL", (uid,)
            ).fetchone()[0]
            return {"items": [
                {"id": n, "permit_id": pid, "kind": kind, "title": title,
                 "message": message, "created_at": created, "read_at": read}
                for n, pid, kind, title, message, created, read in rows
            ], "unread_count": unread}
        return self._run(token, ("lineman", "operator", "crew"), work)

    def mark_notification_read_as(self, token, notification_id):
        def work(db, uid, name, role):
            row = db.execute(
                "SELECT id FROM notifications WHERE id=? AND user_id=?",
                (notification_id, uid)
            ).fetchone()
            if not row:
                return False
            db.execute(
                "UPDATE notifications SET read_at=? WHERE id=? AND user_id=? AND read_at IS NULL",
                (utcnow().isoformat(), notification_id, uid)
            )
            return True
        return self._run(token, ("lineman", "operator", "crew"), work)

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

    @staticmethod
    def _valid_pin(pin):
        return isinstance(pin, str) and pin.isdigit() and 6 <= len(pin) <= 12

    def accounts_as(self, token):
        def work(db, uid, name, role):
            rows = db.execute("SELECT id, name, role, active FROM users ORDER BY role, name").fetchall()
            return {"items": [{"id": i, "name": n, "role": r, "active": bool(a)}
                              for i, n, r, a in rows]}
        return self._run(token, ("operator",), work)

    def sync_demo_pins(self, pins_by_name):
        """Ensure canonical is_demo=1 accounts are active and match configured demo PINs."""
        with self._tx() as db:
            for name in demo_config.DEMO_NAMES:
                pin = pins_by_name.get(name)
                if not pin or not self._valid_pin(pin):
                    continue
                row = db.execute(
                    "SELECT id, pin_hash, salt, active FROM users WHERE name=? AND is_demo=1",
                    (name,),
                ).fetchone()
                if not row:
                    continue
                uid, stored_hash, stored_salt, active = row
                already_matches = (
                    bool(active)
                    and stored_hash
                    and stored_salt
                    and hmac.compare_digest(pin_hash(pin, stored_salt), stored_hash)
                )
                if already_matches:
                    continue
                salt = secrets.token_hex(16)
                db.execute(
                    "UPDATE users SET active=1, pin_hash=?, salt=?, failed=0, locked_until=NULL "
                    "WHERE id=? AND is_demo=1",
                    (pin_hash(pin, salt), salt, uid),
                )
                self._log(db, "setup", uid, "demo_pin_synced")

    def demo_accounts_public(self, workspace=None):
        """Return demo account credentials ONLY when LC_SHOW_DEMO_PINS is enabled."""
        if not demo_config.show_demo_pins():
            return {"enabled": False, "notice": "", "accounts": []}
        pins = demo_config.configured_demo_pins()
        db = self._connect()
        try:
            rows = db.execute(
                "SELECT name, role FROM users WHERE is_demo=1 AND active=1"
            ).fetchall()
        finally:
            db.close()
        active_demo = {(n, r) for n, r in rows}
        items = []
        for acct in demo_config.DEMO_ACCOUNTS:
            if (acct["name"], acct["role"]) not in active_demo:
                continue
            if workspace and acct["workspace"] != workspace:
                continue
            items.append({
                "name": acct["name"],
                "role": acct["role"],
                "role_label": acct["role_label"],
                "workspace": acct["workspace"],
                "pin": pins[acct["name"]],
            })
        return {"enabled": True, "notice": demo_config.DEMO_NOTICE, "accounts": items}

    def deactivate_account_as(self, token, account_id):
        def work(db, uid, actor, actor_role):
            row = db.execute("SELECT id, name, role, active, is_demo FROM users WHERE id=?", (account_id,)).fetchone()
            if not row:
                raise AuthError(404, "Account not found.")
            target_id, target_name, target_role, active, is_demo = row
            if demo_config.show_demo_pins() and is_demo:
                self._log_admin_detail(
                    db, actor, uid, "account_demo_protected",
                    f"target_account_id={target_id}; reason=demo_pin_display_enabled",
                )
                return {"blocked": "Seeded demo accounts cannot be deactivated while LC_SHOW_DEMO_PINS is enabled."}
            if not active:
                return {"id": target_id, "active": False}
            if target_role == "operator":
                count = db.execute(
                    "SELECT COUNT(*) FROM users WHERE role='operator' AND active=1"
                ).fetchone()[0]
                if count <= 1:
                    detail = f"target_account_id={target_id}; target_account={target_name}; reason=last_active_operator"
                    self._log_admin_detail(db, actor, uid, "account_deactivation_blocked_last_operator", detail)
                    return {"blocked": "The last active operator cannot be deactivated."}
            live = db.execute(
                "SELECT 1 FROM permits WHERE holder_id=? AND state IN "
                "('READBACK','APPROVAL','ACTIVE','RETURNING') LIMIT 1", (target_id,)
            ).fetchone()
            assigned = db.execute(
                "SELECT 1 FROM permits p JOIN permit_crew c ON c.permit_id=p.id "
                "WHERE c.user_id=? AND p.state IN ('READBACK','APPROVAL','ACTIVE','RETURNING') LIMIT 1",
                (target_id,)
            ).fetchone()
            if live or assigned:
                detail = f"target_account_id={target_id}; target_account={target_name}; reason=active_permit_assignment"
                self._log_admin_detail(db, actor, uid, "account_deactivation_blocked_active_permit", detail)
                return {"blocked": "Account is assigned to an active permit. Complete the workflow before deactivation."}
            db.execute("UPDATE users SET active=0 WHERE id=?", (target_id,))
            db.execute("DELETE FROM sessions WHERE user_id=?", (target_id,))
            self._log_admin_detail(db, actor, uid, "account_deactivated",
                                   f"target_account_id={target_id}; target_account={target_name}")
            return {"id": target_id, "active": False}
        result = self._run(token, ("operator",), work)
        if "blocked" in result:
            raise AuthError(409, result["blocked"])
        return result

    def _log_admin_detail(self, db, actor, actor_id, action, detail):
        pid, session = self._load(db)
        state = session.get("state", "IDLE")
        db.execute(
            "INSERT INTO events(permit_id, actor, action, from_state, to_state, created_at, actor_id, detail) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (pid, actor, action, state, state, utcnow().isoformat(), actor_id, detail)
        )


    def crew_candidates_as(self, token):
        def work(db, uid, name, role):
            rows = db.execute("SELECT id, name, active FROM users WHERE role='crew' ORDER BY name").fetchall()
            return {"items":[{"id":i,"name":n,"active":bool(a)} for i,n,a in rows]}
        return self._run(token, ("operator",), work)

    def permit_crew_as(self, token):
        def work(db, uid, name, role):
            row = db.execute("SELECT id,state FROM permits ORDER BY id DESC LIMIT 1").fetchone()
            if not row:
                return {"permit_id":None,"state":"IDLE","items":[]}
            pid,state=row
            rows=db.execute("SELECT u.id,u.name,u.active,c.cleared_at FROM permit_crew c JOIN users u ON u.id=c.user_id WHERE c.permit_id=? ORDER BY u.name",(pid,)).fetchall()
            return {"permit_id":pid,"state":state,"items":[{"id":i,"name":n,"active":bool(a),"confirmed":cleared is not None,"confirmed_at":cleared} for i,n,a,cleared in rows]}
        return self._run(token, ("operator",), work)

    def replace_permit_crew_as(self, token, account_ids):
        if not isinstance(account_ids,list) or not account_ids or len(account_ids)>20:
            raise AuthError(422,"Select between 1 and 20 crew members.")
        if any(type(i) is not int or i<1 for i in account_ids) or len(set(account_ids))!=len(account_ids):
            raise AuthError(422,"Crew selections must be unique valid account IDs.")
        def work(db, uid, actor, role):
            permit=db.execute("SELECT id,state FROM permits ORDER BY id DESC LIMIT 1").fetchone()
            if not permit:
                raise AuthError(409,"There is no permit to assign crew to.")
            pid,state=permit
            if state not in ("READBACK","APPROVAL"):
                self._log_admin_detail(db,actor,uid,"crew_assignment_blocked_state",f"permit_id={pid}; state={state}")
                raise AuthError(409,"Crew assignments can only change before operator approval.")
            marks=",".join("?" for _ in account_ids)
            rows=db.execute(f"SELECT id,name,active FROM users WHERE role='crew' AND id IN ({marks})",tuple(account_ids)).fetchall()
            if len(rows)!=len(account_ids):
                raise AuthError(422,"Every selected account must be an existing crew account.")
            inactive=[n for _,n,a in rows if not a]
            if inactive:
                raise AuthError(409,"Inactive crew accounts cannot be assigned.")
            old=db.execute("SELECT user_id FROM permit_crew WHERE permit_id=?",(pid,)).fetchall()
            old_ids={r[0] for r in old}; new_ids=set(account_ids)
            removed=old_ids-new_ids; added=new_ids-old_ids
            if removed:
                marks2=",".join("?" for _ in removed)
                db.execute(f"DELETE FROM permit_crew WHERE permit_id=? AND user_id IN ({marks2})",(pid,*sorted(removed)))
            for account_id in sorted(added):
                db.execute("INSERT INTO permit_crew(permit_id,user_id) VALUES(?,?)",(pid,account_id))
            names=", ".join(n for _,n,_ in sorted(rows,key=lambda x:x[1]))
            self._log_admin_detail(db,actor,uid,"crew_assignment_updated",f"permit_id={pid}; assigned_account_ids={','.join(map(str,sorted(new_ids)))}; added={','.join(map(str,sorted(added)))}; removed={','.join(map(str,sorted(removed)))}")
            if added or removed:
                self._notify_users(db,new_ids,pid,"crew_assigned","Assigned to an LC permit",f"You are on the crew roster for synthetic permit #{pid}.")
            if removed:
                self._notify_users(db,removed,pid,"crew_unassigned","Removed from an LC permit",f"You are no longer assigned to synthetic permit #{pid}.")
            return {"permit_id":pid,"state":state,"assigned":[{"id":i,"name":n} for i,n,_ in sorted(rows,key=lambda x:x[1])]}
        return self._run(token,("operator",),work)

    def reset_account_pin_as(self, token, account_id, pin):
        if not self._valid_pin(pin):
            raise AuthError(422, "PIN must contain 6–12 digits.")
        salt = secrets.token_hex(16)
        def work(db, uid, actor, actor_role):
            row = db.execute("SELECT id, active, is_demo FROM users WHERE id=?", (account_id,)).fetchone()
            if not row:
                raise AuthError(404, "Account not found.")
            if demo_config.show_demo_pins() and row[2]:
                self._log_admin_detail(
                    db, actor, uid, "account_demo_protected",
                    f"target_account_id={account_id}; reason=demo_pin_display_enabled",
                )
                return {"blocked": "Seeded demo account PINs cannot be changed while LC_SHOW_DEMO_PINS is enabled."}
            if not row[1]:
                raise AuthError(409, "Cannot reset the PIN of a deactivated account.")
            db.execute(
                "UPDATE users SET pin_hash=?, salt=?, failed=0, locked_until=NULL WHERE id=?",
                (pin_hash(pin, salt), salt, account_id)
            )
            db.execute("DELETE FROM sessions WHERE user_id=?", (account_id,))
            self._log_admin_detail(db, actor, uid, "account_pin_reset",
                                   f"target_account_id={account_id}")
            return {"id": account_id, "pin_reset": True, "sessions_invalidated": True}
        result = self._run(token, ("operator",), work)
        if "blocked" in result:
            raise AuthError(409, result["blocked"])
        return result

    def operator_event_as(self, token, action, detail=None):
        """Write a fixed operator audit event without storing user-supplied text or document content."""
        allowed = {
            "mayura_translation_completed",
            "document_ai_check_completed",
            "dictate_transcribed",
            "dictate_note_saved",
        }
        if action not in allowed:
            raise AuthError(422, "Unsupported operator audit event.")
        if action in {"document_ai_check_completed", "dictate_transcribed", "dictate_note_saved"} and detail:
            safe_detail = str(detail)[:300]
        elif action == "dictate_transcribed":
            safe_detail = "provider=dictate-v1; audio=not_stored; content=not_stored"
        elif action == "dictate_note_saved":
            safe_detail = "provider=dictate-v1; content=not_stored"
        else:
            safe_detail = "provider=mayura:v1; content=not_stored"
        def work(db, uid, actor, role):
            self._log_admin_detail(db, actor, uid, action, safe_detail)
        return self._run(token, ("operator",), work)

    def add_operator_note_as(self, token, note_text, language_code="en-IN", permit_id=None, source_model=None):
        """Append an advisory operator shift note without touching permit state or auditing content."""
        cleaned = note_text.strip() if isinstance(note_text, str) else ""
        if not cleaned or "\x00" in note_text:
            raise AuthError(422, "Enter non-empty note text without null characters.")
        if len(cleaned) > 2000:
            raise AuthError(422, "Shift note must be 2000 characters or fewer.")
        lang = str(language_code or "en-IN").strip()[:16]
        if lang not in {"auto", "en-IN", "te-IN", "hi-IN"}:
            raise AuthError(422, "Unsupported note language.")
        safe_model = str(source_model).strip()[:64] if isinstance(source_model, str) and source_model.strip() else "manual-edit"

        def work(db, uid, actor, role):
            linked_pid = None
            if permit_id is not None:
                row = db.execute("SELECT id FROM permits WHERE id=?", (int(permit_id),)).fetchone()
                if not row:
                    raise AuthError(404, "Referenced permit not found.")
                linked_pid = row[0]
            stamp = utcnow().isoformat()
            cur = db.execute(
                "INSERT INTO operator_notes(author_id, author_name, permit_id, language_code, note_text, source_model, created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (uid, actor, linked_pid, lang, cleaned, safe_model, stamp),
            )
            # Audit category only — never write note text to the audit log.
            self._log_admin_detail(
                db, actor, uid, "dictate_note_saved",
                f"note_id={cur.lastrowid}; lang={lang}; model={safe_model}; content=not_stored",
            )
            return {
                "id": cur.lastrowid,
                "author_name": actor,
                "permit_id": linked_pid,
                "language_code": lang,
                "note_text": cleaned,
                "source_model": safe_model,
                "created_at": stamp,
                "append_only": True,
            }

        return self._run(token, ("operator",), work)

    def list_operator_notes_as(self, token, limit=50):
        """Read latest append-only advisory operator shift notes (operator-only)."""
        safe_limit = max(1, min(int(limit), 200))

        def work(db, uid, actor, role):
            rows = db.execute(
                "SELECT id, author_name, permit_id, language_code, note_text, source_model, created_at "
                "FROM operator_notes ORDER BY id DESC LIMIT ?",
                (safe_limit,),
            ).fetchall()
            return [
                {
                    "id": r[0],
                    "author_name": r[1],
                    "permit_id": r[2],
                    "language_code": r[3],
                    "note_text": r[4],
                    "source_model": r[5],
                    "created_at": r[6],
                }
                for r in rows
            ]

        return self._run(token, ("operator",), work)

    def _log(self, db, actor, actor_id, action):
        pid, session = self._load(db)
        state = session.get("state", "IDLE")
        self._event(db, pid, actor, action, None, state, state, actor_id)

    def login(self, name, pin, rotate_token=None):
        error = token = None
        now_stamp = utcnow()
        if not isinstance(name, str) or not isinstance(pin, str) or not name.strip() or not pin or len(name) > 64 or len(pin) > 32:
            with self._tx() as db:
                db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now_stamp.isoformat(),))
                self._log(db, "anonymous", None, "login_failed")
            raise AuthError(401, "Wrong name or PIN.")
        with self._tx() as db:
            db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now_stamp.isoformat(),))
            if rotate_token and isinstance(rotate_token, str):
                db.execute("DELETE FROM sessions WHERE token_hash=?", (digest(rotate_token),))
            row = db.execute("SELECT id, name, role, pin_hash, salt, failed, locked_until, active "
                             "FROM users WHERE name=?", (name,)).fetchone()
            if not row or not row[3] or not row[4]:
                hmac.compare_digest(pin_hash(pin, _DUMMY_SALT), _DUMMY_HASH)
                self._log(db, "anonymous", None, "login_failed")
                error = AuthError(401, "Wrong name or PIN.")
            else:
                uid, name, role, stored, salt, failed, locked, active = row
                if locked and datetime.fromisoformat(locked) > now_stamp:
                    hmac.compare_digest(pin_hash(pin, _DUMMY_SALT), _DUMMY_HASH)
                    self._log(db, name, uid, "login_locked")
                    error = AuthError(429, "Account locked. Try again later.")
                elif not hmac.compare_digest(pin_hash(pin, salt), stored):
                    failed += 1
                    until = (now_stamp + LOCK).isoformat() if failed >= MAX_FAILS else None
                    db.execute("UPDATE users SET failed=?, locked_until=? WHERE id=?",
                               (0 if until else failed, until, uid))
                    self._log(db, name, uid, "login_failed")
                    error = AuthError(401, "Wrong name or PIN.")
                elif not active:
                    self._log(db, name, uid, "login_inactive")
                    error = AuthError(401, "Account is inactive. Contact an operator.")
                else:
                    token = secrets.token_urlsafe(32)
                    db.execute("UPDATE users SET failed=0, locked_until=NULL WHERE id=?", (uid,))
                    db.execute("INSERT INTO sessions VALUES(?,?,?)",
                               (digest(token), uid, (now_stamp + SESSION).isoformat()))
                    self._log(db, name, uid, "login_success")
        if error:
            raise error
        self.personality.reset_user(f"u:{uid}")
        return {"token": token, "name": name, "role": role, "expires_in": int(SESSION.total_seconds())}

    def _check(self, db, token, roles):
        """Return (user, error). The caller raises after commit so the refusal stays logged."""
        if not token or not isinstance(token, str):
            self._log(db, "anonymous", None, "unauthenticated")
            return None, AuthError(401, "Please log in.")
        row = db.execute("SELECT u.id, u.name, u.role, s.expires_at FROM sessions s "
                         "JOIN users u ON u.id=s.user_id WHERE s.token_hash=?", (digest(token),)).fetchone()
        if not row:
            self._log(db, "anonymous", None, "unauthenticated")
            return None, AuthError(401, "Please log in.")
        uid, name, role, expires = row
        active_row = db.execute("SELECT active FROM users WHERE id=?", (uid,)).fetchone()
        if not active_row or not active_row[0]:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (digest(token),))
            self._log(db, name, uid, "session_inactive")
            return None, AuthError(401, "Account is inactive. Contact an operator.")
        if datetime.fromisoformat(expires) <= utcnow():
            db.execute("DELETE FROM sessions WHERE token_hash=?", (digest(token),))
            self._log(db, name, uid, "session_expired")
            return None, AuthError(401, "Session expired. Log in again.")
        if role not in roles:
            self._log(db, name, uid, "denied")
            return None, AuthError(403, "Your role cannot do this.")
        return (uid, name, role), None

    def session_info(self, token):
        def work(db, uid, name, role):
            row = db.execute("SELECT expires_at FROM sessions WHERE token_hash=?", (digest(token),)).fetchone()
            remaining = max(0, int((datetime.fromisoformat(row[0]) - utcnow()).total_seconds())) if row else 0
            return {"name": name, "role": role, "expires_in": remaining}
        return self._run(token, ("lineman", "operator", "crew"), work)

    def prune_expired_sessions(self):
        with self._tx() as db:
            cur = db.execute("DELETE FROM sessions WHERE expires_at <= ?", (utcnow().isoformat(),))
            return cur.rowcount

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
            db.execute("DELETE FROM sessions WHERE expires_at <= ?", (utcnow().isoformat(),))
            self._log(db, name, uid, "logout")
            self.personality.reset_user(f"u:{uid}")
        self._run(token, ("lineman", "operator", "crew"), work)

    def note_as(self, token, action):
        self._run(token, ("lineman", "crew"), lambda db, uid, name, role: self._log(db, name, uid, action))

    def voice_as(self, token, heard, gate=None, language_code="te-IN"):
        def work(db, uid, name, role):
            previous_event = db.execute("SELECT COALESCE(MAX(id),0) FROM events").fetchone()[0]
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
            reply, state = self._voice(db, heard, name, uid, allow, gate, language_code)
            # Route all audit events emitted by this voice operation.
            self._notify_workflow_events(db, previous_event)
            return reply, state

        reply, state = self._run(token, ("lineman", "crew"), work)
        if reply is None:
            raise AuthError(403, "Sorry sir, you can only confirm your own account. Please say your own name followed by clear.")
        return reply, state

    def clear_as(self, token):
        def work(db, uid, name, role):
            state = self._load(db)[1].get("state", "IDLE")
            if state != "RETURNING":
                self._log(db, name, uid, "blocked")
                return None, state
            pid = self._load(db)[0]
            assigned = db.execute("SELECT 1 FROM permit_crew WHERE permit_id=? AND user_id=?", (pid, uid)).fetchone()
            if not assigned:
                self._log_admin_detail(db, name, uid, "crew_confirmation_blocked_unassigned", f"permit_id={pid}; reason=not_assigned")
                return None, state
            previous_event = db.execute("SELECT COALESCE(MAX(id),0) FROM events").fetchone()[0]
            reply, after = self._voice(db, f"{name} clear", name, uid)
            self._notify_workflow_events(db, previous_event)
            return reply, after

        reply, state = self._run(token, ("crew",), work)
        if reply is None and state == "RETURNING":
            raise AuthError(403, "You are not assigned to this permit.")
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
        def work(db, uid, name, role):
            previous_event = db.execute("SELECT COALESCE(MAX(id),0) FROM events").fetchone()[0]
            ok = self._decide(db, action, name, uid)
            event = db.execute(
                "SELECT permit_id, action FROM events WHERE id>? ORDER BY id LIMIT 1",
                (previous_event,)
            ).fetchone()
            if ok and event and event[0] is not None:
                pid, label = event
                recipients = self._notify_permit_people(db, pid)
                if label == "approval":
                    self._notify_users(db, recipients, pid, "permit_approved",
                                       "LC request approved", f"Permit #{pid} was approved by the operator.")
                elif label == "rejection":
                    self._notify_users(db, recipients, pid, "permit_rejected",
                                       "LC request rejected", f"Permit #{pid} was rejected by the operator.")
            return ok
        return self._run(token, ("operator",), work)

    def demo_reset_as(self, token):
        """Flag-gated operator reset: closes open synthetic permits without deleting permits or audit."""
        import os as _os
        if _os.getenv("LC_ALLOW_DEMO_RESET", "off").strip().lower() not in {"1", "true", "on", "yes"}:
            raise AuthError(503, "Demo reset is disabled by server configuration (LC_ALLOW_DEMO_RESET=off).")

        def work(db, uid, actor, role):
            stamp = utcnow().isoformat()
            open_rows = db.execute(
                "SELECT id, state FROM permits WHERE state IN ('READBACK','APPROVAL','ACTIVE','RETURNING') ORDER BY id"
            ).fetchall()
            for pid, prior_state in open_rows:
                db.execute("UPDATE permits SET state='CANCELLED', updated_at=? WHERE id=?", (stamp, pid))
                self._event(
                    db, pid, actor, "demo_reset", None, prior_state, "CANCELLED", uid,
                    detail="reason=operator_demo_reset; rows_preserved=true",
                )
            if not open_rows:
                self._log_admin_detail(
                    db, actor, uid, "demo_reset",
                    "reason=operator_demo_reset; closed=0; rows_preserved=true",
                )
            db.execute("INSERT OR REPLACE INTO app_meta(key, value) VALUES('last_demo_reset_at', ?)", (stamp,))
            return {
                "ok": True,
                "closed_count": len(open_rows),
                "rows_preserved": True,
                "last_demo_reset_at": stamp,
            }

        return self._run(token, ("operator",), work)

    def field_overview_as(self, token):
        """Read-only workflow confirmation and feeder overview for lineman, crew, and operator.

        Preserves crew privacy: crew callers receive aggregate confirmation counts and only
        their own confirmation record, never other crew members' names or timestamps.
        Never mutates permit or audit state.
        """
        status_labels = {
            "IDLE": "No permit",
            "READBACK": "Awaiting read-back",
            "APPROVAL": "Pending approval",
            "ACTIVE": "LC Active",
            "RETURNING": "Returning",
            "RETURNED": "Returned",
            "REJECTED": "Rejected",
            "MISMATCH": "Mismatch",
            "CANCELLED": "Cancelled",
        }
        live_states = ("READBACK", "APPROVAL", "ACTIVE", "RETURNING")

        def work(db, uid, name, role):
            permit = db.execute(
                "SELECT p.id, p.feeder_id, f.name, p.section, p.state, u.name, p.created_at, p.updated_at "
                "FROM permits p JOIN feeders f ON f.id=p.feeder_id "
                "JOIN users u ON u.id=p.holder_id ORDER BY p.id DESC LIMIT 1"
            ).fetchone()

            latest_permit = None
            if permit:
                pid, feeder_id, feeder_name, section, state, holder, created_at, updated_at = permit
                ev_rows = db.execute(
                    "SELECT action, actor, created_at, detail FROM events "
                    "WHERE permit_id=? AND action IN "
                    "('request','readback_ok','approval','rejection','return_requested','returned','mismatch','cancelled') "
                    "ORDER BY id DESC",
                    (pid,),
                ).fetchall()
                ev_by_action = {}
                for act, act_actor, act_time, act_detail in ev_rows:
                    if act not in ev_by_action:
                        ev_by_action[act] = (act_actor, act_time, act_detail)

                crew_rows = db.execute(
                    "SELECT u.id, u.name, c.cleared_at FROM permit_crew c "
                    "JOIN users u ON u.id=c.user_id WHERE c.permit_id=? ORDER BY u.name",
                    (pid,),
                ).fetchall()
                crew_total = len(crew_rows)
                crew_confirmed = sum(1 for _, _, stamp in crew_rows if stamp is not None)
                own_row = next(((u_id, n, stamp) for u_id, n, stamp in crew_rows if u_id == uid), None)

                own_confirmation = None
                if role == "crew":
                    own_confirmation = {
                        "name": name,
                        "assigned": own_row is not None,
                        "confirmation_required": bool(own_row is not None and state == "RETURNING"),
                        "confirmed": bool(own_row is not None and own_row[2] is not None),
                        "confirmed_at": own_row[2] if own_row is not None else None,
                    }

                crew_list = (
                    [{"name": n, "confirmed": stamp is not None, "confirmed_at": stamp}
                     for _, n, stamp in crew_rows]
                    if role in ("lineman", "operator") else []
                )

                approval = ev_by_action.get("approval")
                rejection = ev_by_action.get("rejection")
                readback_ok = ev_by_action.get("readback_ok")
                return_req = ev_by_action.get("return_requested")
                returned = ev_by_action.get("returned")

                latest_permit = {
                    "id": pid,
                    "feeder_id": feeder_id,
                    "feeder_name": feeder_name,
                    "section": section,
                    "state": state,
                    "status_label": status_labels.get(state, state),
                    "holder": holder,
                    "created_at": created_at,
                    "updated_at": updated_at,
                    "readback_confirmed_at": readback_ok[1] if readback_ok else None,
                    "approved_by": approval[0] if approval else None,
                    "approved_at": approval[1] if approval else None,
                    "rejected_by": rejection[0] if rejection else None,
                    "rejected_at": rejection[1] if rejection else None,
                    "rejected_reason": rejection[2] if (rejection and rejection[2]) else None,
                    "return_requested_by": return_req[0] if return_req else None,
                    "return_requested_at": return_req[1] if return_req else None,
                    "returned_at": returned[1] if returned else None,
                    "crew_total": crew_total,
                    "crew_confirmed": crew_confirmed,
                    "crew": crew_list,
                    "own_confirmation": own_confirmation,
                }

            feeder_rows = db.execute("SELECT id, name FROM feeders ORDER BY id").fetchall()
            feeders = []
            for fid, fname in feeder_rows:
                # Prefer any open/live permit on this feeder; otherwise fall back to its latest permit.
                f_permit = db.execute(
                    "SELECT p.id, p.section, p.state, p.updated_at FROM permits p "
                    "WHERE p.feeder_id=? AND p.state IN (?,?,?,?) "
                    "ORDER BY p.id DESC LIMIT 1",
                    (fid, *live_states),
                ).fetchone()
                if not f_permit:
                    f_permit = db.execute(
                        "SELECT p.id, p.section, p.state, p.updated_at FROM permits p "
                        "WHERE p.feeder_id=? ORDER BY p.id DESC LIMIT 1",
                        (fid,),
                    ).fetchone()
                if f_permit:
                    fpid, fsec, fst, fupd = f_permit
                    f_total, f_conf = db.execute(
                        "SELECT COUNT(*), COUNT(cleared_at) FROM permit_crew WHERE permit_id=?",
                        (fpid,),
                    ).fetchone()
                    feeders.append({
                        "feeder_id": fid,
                        "feeder_name": fname,
                        "permit_id": fpid,
                        "section": fsec,
                        "current_state": fst,
                        "status_label": status_labels.get(fst, fst),
                        "crew_confirmed": f_conf,
                        "crew_total": f_total,
                        "updated_at": fupd,
                        "charge_safety": "NOT_ASSESSED_BY_THIS_PROTOTYPE",
                    })
                else:
                    feeders.append({
                        "feeder_id": fid,
                        "feeder_name": fname,
                        "permit_id": None,
                        "section": None,
                        "current_state": "IDLE",
                        "status_label": "No permit",
                        "crew_confirmed": 0,
                        "crew_total": 0,
                        "updated_at": None,
                        "charge_safety": "NOT_ASSESSED_BY_THIS_PROTOTYPE",
                    })

            return {
                "role": role,
                "viewer": name,
                "latest_permit": latest_permit,
                "feeders": feeders,
                "storage": self.storage_status(db),
                "scope": "SYNTHETIC_DEMO_ONLY",
                "electrical_safety_assessment": False,
            }

        return self._run(token, ("lineman", "operator", "crew"), work)

    def dashboard_as(self, token):
        """Read-only operator dashboard data; never mutates permit or audit state."""
        import json as _json
        import os as _os
        prism_enabled = _os.getenv("LC_PRISM_ENABLED", "off").strip().lower() in {"1", "true", "on", "yes"}
        def work(db, uid, name, role):
            prism_row = db.execute(
                "SELECT detail, created_at FROM events WHERE action='prism_check' ORDER BY id DESC LIMIT 1"
            ).fetchone()
            latest_prism = None
            if prism_row and prism_row[0]:
                try:
                    parsed = _json.loads(prism_row[0])
                    latest_prism = {
                        "verdict": parsed.get("verdict"),
                        "amb_band": parsed.get("amb_band"),
                        "neg_band": parsed.get("neg_band"),
                        "created_at": prism_row[1],
                    }
                except ValueError:
                    latest_prism = None
            permit = db.execute(
                "SELECT p.id, p.feeder_id, f.name, p.section, p.state, u.name, p.created_at, p.updated_at "
                "FROM permits p JOIN feeders f ON f.id=p.feeder_id "
                "JOIN users u ON u.id=p.holder_id ORDER BY p.id DESC LIMIT 1"
            ).fetchone()
            if not permit:
                return {"permit": None, "crew": [], "audit": [],
                        "prism_enabled": prism_enabled, "latest_prism": latest_prism,
                        "storage": self.storage_status(db)}
            pid, feeder_id, feeder_name, section, state, holder, created, updated = permit
            crew_rows = db.execute("SELECT u.name, c.cleared_at FROM permit_crew c JOIN users u ON u.id=c.user_id WHERE c.permit_id=? ORDER BY u.name", (pid,)).fetchall()
            audit_rows = db.execute("SELECT actor, action, from_state, to_state, created_at FROM events WHERE permit_id=? ORDER BY id DESC LIMIT 20", (pid,)).fetchall()
            return {"permit": {"id": pid, "feeder_id": feeder_id, "feeder_name": feeder_name, "section": section, "state": state, "holder": holder, "created_at": created, "updated_at": updated},
                    "crew": [{"name": n, "cleared": stamp is not None, "cleared_at": stamp} for n, stamp in crew_rows],
                    "audit": [{"actor": actor, "action": action, "from_state": before, "to_state": after, "created_at": stamp} for actor, action, before, after, stamp in audit_rows],
                    "prism_enabled": prism_enabled, "latest_prism": latest_prism,
                    "storage": self.storage_status(db)}
        return self._run(token, ("operator",), work)
