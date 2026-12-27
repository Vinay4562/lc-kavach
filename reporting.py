"""Read-only permit history, searchable audit, analytics and PDF report projections.

All records are synthetic demonstration data. Nothing in this module changes permit state.
"""
import csv
import io
import re
from datetime import date, datetime, timezone

from store import LIVE

_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _csv_safe(value):
    """Neutralize spreadsheet formula injection in exported CSV cells."""
    if value is None:
        return ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    text = _CTRL_RE.sub("", str(value))
    stripped = text.lstrip(" ")
    if text and (text[0] in ("=", "+", "-", "@", "\t", "\r")
                 or (stripped and stripped[0] in ("=", "+", "-", "@"))):
        return "'" + text
    return text


def _like_pattern(value):
    """Escape SQLite LIKE wildcards so searches match literal characters."""
    escaped = (str(value).strip().lower()[:100]
               .replace("\\", "\\\\")
               .replace("%", "\\%")
               .replace("_", "\\_"))
    return f"%{escaped}%"


def _date_range(from_date=None, to_date=None):
    start = end = None
    try:
        if from_date:
            start = date.fromisoformat(str(from_date)).isoformat()
        if to_date:
            end = date.fromisoformat(str(to_date)).isoformat()
    except ValueError as exc:
        raise ValueError("Dates must use YYYY-MM-DD format.") from exc
    if start and end and start > end:
        raise ValueError("from_date must be on or before to_date.")
    return start, end


def _date_clause(column, start, end):
    clauses, values = [], []
    if start:
        clauses.append(f"date({column}) >= date(?)")
        values.append(start)
    if end:
        clauses.append(f"date({column}) <= date(?)")
        values.append(end)
    return clauses, values


def permit_history(db, limit=100):
    limit = max(1, min(int(limit), 500))
    rows = db.execute(
        "SELECT p.id,p.feeder_id,f.name,p.section,p.state,u.name,p.created_at,p.updated_at,"
        "(SELECT COUNT(*) FROM permit_crew c WHERE c.permit_id=p.id),"
        "(SELECT COUNT(*) FROM permit_crew c WHERE c.permit_id=p.id AND c.cleared_at IS NOT NULL) "
        "FROM permits p JOIN feeders f ON f.id=p.feeder_id JOIN users u ON u.id=p.holder_id "
        "ORDER BY p.id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(id=r[0], feeder_id=r[1], feeder_name=r[2], section=r[3], state=r[4],
                 holder=r[5], created_at=r[6], updated_at=r[7], crew_required=r[8],
                 crew_confirmed=r[9]) for r in rows]


def feeder_board(db):
    rows = db.execute(
        "SELECT f.id,f.name,COUNT(DISTINCT CASE WHEN p.state IN ('READBACK','APPROVAL','ACTIVE','RETURNING') THEN p.id END),"
        "COUNT(DISTINCT CASE WHEN p.state='RETURNING' THEN p.id END),"
        "COUNT(DISTINCT CASE WHEN p.state='RETURNING' THEN c.user_id END),"
        "COUNT(DISTINCT CASE WHEN p.state='RETURNING' AND c.cleared_at IS NOT NULL THEN c.user_id END) "
        "FROM feeders f LEFT JOIN permits p ON p.feeder_id=f.id "
        "LEFT JOIN permit_crew c ON c.permit_id=p.id GROUP BY f.id,f.name ORDER BY f.id").fetchall()
    return [dict(feeder_id=fid, feeder_name=name, open_permits=open_count,
                 returning_permits=returning, crew_confirmations_required=required,
                 crew_confirmations_recorded=confirmed,
                 prototype_status="HAS_OPEN_PERMIT" if open_count else "NO_OPEN_PERMIT",
                 charge_safety="NOT_ASSESSED_BY_THIS_PROTOTYPE")
            for fid, name, open_count, returning, required, confirmed in rows]


def audit_history(db, limit=250):
    limit = max(1, min(int(limit), 1000))
    rows = db.execute(
        "SELECT id,permit_id,actor,action,from_state,to_state,created_at,detail "
        "FROM events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(id=r[0], permit_id=r[1], actor=r[2], action=r[3],
                 from_state=r[4], to_state=r[5], created_at=r[6],
                 detail=r[7] if (str(r[3]).startswith("account_deactivation_blocked_")
                                 or str(r[3]).startswith("crew_assignment_")) else None)
            for r in rows]


def searchable_audit(db, q=None, action=None, actor=None, permit_id=None,
                     from_date=None, to_date=None, limit=100, offset=0):
    start, end = _date_range(from_date, to_date)
    limit = max(1, min(int(limit), 500))
    offset = max(0, int(offset))
    clauses, values = _date_clause("e.created_at", start, end)
    if q and str(q).strip():
        term = _like_pattern(q)
        clauses.append("(lower(e.actor) LIKE ? ESCAPE '\\' OR lower(e.action) LIKE ? ESCAPE '\\' OR "
                       "CAST(e.id AS TEXT) LIKE ? ESCAPE '\\' OR CAST(COALESCE(e.permit_id,'') AS TEXT) LIKE ? ESCAPE '\\' "
                       "OR lower(e.from_state) LIKE ? ESCAPE '\\' OR lower(e.to_state) LIKE ? ESCAPE '\\')")
        values.extend([term] * 6)
    if action:
        clauses.append("e.action = ?")
        values.append(str(action)[:80])
    if actor and str(actor).strip():
        clauses.append("lower(e.actor) LIKE ? ESCAPE '\\'")
        values.append(_like_pattern(actor))
    if permit_id is not None:
        pid = int(permit_id)
        if pid < 1:
            raise ValueError("permit_id must be a positive integer.")
        clauses.append("e.permit_id = ?")
        values.append(pid)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    total = db.execute("SELECT COUNT(*) FROM events e" + where, values).fetchone()[0]
    rows = db.execute(
        "SELECT e.id,e.permit_id,e.actor,e.action,e.from_state,e.to_state,e.created_at,e.detail "
        "FROM events e" + where + " ORDER BY e.id DESC LIMIT ? OFFSET ?",
        [*values, limit, offset]).fetchall()
    items = [dict(id=r[0], permit_id=r[1], actor=r[2], action=r[3],
                  from_state=r[4], to_state=r[5], created_at=r[6],
                  detail=r[7] if (str(r[3]).startswith("account_deactivation_blocked_")
                                  or str(r[3]).startswith("crew_assignment_")
                                  or str(r[3]).startswith("document_ai_check_")
                                  or str(r[3]) == "prism_check") else None)
             for r in rows]
    return {"items": items, "total": total, "limit": limit, "offset": offset}


def permit_timeline(db, permit_id):
    permit_id = int(permit_id)
    row = db.execute(
        "SELECT p.id,p.feeder_id,f.name,p.section,p.state,u.name,p.created_at,p.updated_at "
        "FROM permits p JOIN feeders f ON f.id=p.feeder_id JOIN users u ON u.id=p.holder_id "
        "WHERE p.id=?", (permit_id,)).fetchone()
    if not row:
        return None
    crew = db.execute(
        "SELECT u.name,c.cleared_at FROM permit_crew c JOIN users u ON u.id=c.user_id "
        "WHERE c.permit_id=? ORDER BY u.name", (permit_id,)).fetchall()
    events = db.execute(
        "SELECT id,actor,action,from_state,to_state,created_at,detail FROM events "
        "WHERE permit_id=? ORDER BY id ASC", (permit_id,)).fetchall()
    return {
        "permit": dict(id=row[0], feeder_id=row[1], feeder_name=row[2], section=row[3],
                       state=row[4], holder=row[5], created_at=row[6], updated_at=row[7]),
        "crew": [dict(name=name, confirmed=cleared is not None, confirmed_at=cleared)
                 for name, cleared in crew],
        "events": [dict(id=e[0], actor=e[1], action=e[2], from_state=e[3],
                        to_state=e[4], created_at=e[5],
                        detail=e[6] if (str(e[2]).startswith("account_deactivation_blocked_")
                                        or str(e[2]).startswith("crew_assignment_")
                                        or str(e[2]).startswith("document_ai_check_")
                                        or str(e[2]) == "prism_check") else None)
                   for e in events],
        "scope": "SYNTHETIC_DEMO_ONLY",
        "electrical_safety_assessment": False,
    }


def operator_activity(db, from_date=None, to_date=None, limit=100):
    start, end = _date_range(from_date, to_date)
    limit = max(1, min(int(limit), 500))
    clauses, values = _date_clause("e.created_at", start, end)
    where = (" AND " + " AND ".join(clauses)) if clauses else ""
    rows = db.execute(
        "SELECT u.id,u.name,COUNT(e.id),MAX(e.created_at) "
        "FROM users u JOIN events e ON e.actor_id=u.id "
        "WHERE u.role='operator'" + where +
        " GROUP BY u.id,u.name ORDER BY COUNT(e.id) DESC, MAX(e.created_at) DESC, u.name LIMIT ?",
        [*values, limit]).fetchall()
    return {"items": [dict(operator_id=r[0], operator=r[1], event_count=r[2],
                           last_activity=r[3]) for r in rows],
            "scope": "SYNTHETIC_DEMO_ONLY"}


def analytics(db, from_date=None, to_date=None):
    start, end = _date_range(from_date, to_date)
    clauses, values = _date_clause("p.created_at", start, end)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    total = db.execute("SELECT COUNT(*) FROM permits p" + where, values).fetchone()[0]
    states = {r[0]: r[1] for r in db.execute(
        "SELECT p.state,COUNT(*) FROM permits p" + where + " GROUP BY p.state ORDER BY p.state",
        values).fetchall()}
    daily = db.execute(
        "SELECT substr(p.created_at,1,10),COUNT(*) FROM permits p" + where +
        " GROUP BY substr(p.created_at,1,10) ORDER BY substr(p.created_at,1,10)", values).fetchall()
    feeders = db.execute(
        "SELECT f.id,f.name,COUNT(p.id) FROM feeders f LEFT JOIN permits p "
        "ON p.feeder_id=f.id" + (" AND " + " AND ".join(
            c.replace("p.created_at", "p.created_at") for c in clauses) if clauses else "") +
        " GROUP BY f.id,f.name ORDER BY COUNT(p.id) DESC,f.name", values).fetchall()
    events = db.execute(
        "SELECT COUNT(*) FROM events e" +
        (" WHERE " + " AND ".join(_date_clause("e.created_at", start, end)[0])
         if start or end else ""),
        _date_clause("e.created_at", start, end)[1]).fetchone()[0]
    return {
        "permit_count": total,
        "permit_states": states,
        "daily_permits": [{"date": r[0], "count": r[1]} for r in daily],
        "feeder_distribution": [{"feeder_id": r[0], "feeder_name": r[1], "permit_count": r[2]}
                                for r in feeders],
        "audit_event_count": events,
        "scope": "SYNTHETIC_DEMO_ONLY",
        "electrical_safety_assessment": False,
    }


def report_summary(db):
    total = db.execute("SELECT COUNT(*) FROM permits").fetchone()[0]
    states = {r[0]: r[1] for r in db.execute("SELECT state,COUNT(*) FROM permits GROUP BY state")}
    events = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    return {"permit_count": total, "permit_states": states, "audit_event_count": events,
            "open_permit_count": sum(v for k, v in states.items() if k in LIVE and k != "RETURNED"),
            "scope": "SYNTHETIC_DEMO_ONLY", "electrical_safety_assessment": False}


def audit_csv(db):
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(["event_id", "permit_id", "actor", "action", "from_state", "to_state", "created_at"])
    for e in audit_history(db, 1000):
        writer.writerow([_csv_safe(e[k]) for k in ("id", "permit_id", "actor", "action", "from_state", "to_state", "created_at")])
    return out.getvalue()


def permit_csv(db):
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(["permit_id", "feeder_id", "feeder_name", "section", "state", "holder",
                     "created_at", "updated_at", "crew_required", "crew_confirmed"])
    for p in permit_history(db, 500):
        writer.writerow([_csv_safe(p[k]) for k in ("id", "feeder_id", "feeder_name", "section", "state",
                                                    "holder", "created_at", "updated_at", "crew_required", "crew_confirmed")])
    return out.getvalue()


def _pdf(title, headers, rows):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import landscape, A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from html import escape

    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=landscape(A4), rightMargin=12*mm, leftMargin=12*mm,
                            topMargin=12*mm, bottomMargin=12*mm, title=title)
    styles = getSampleStyleSheet()
    safe = lambda value: escape(_CTRL_RE.sub("", str(value if value is not None else "—")).encode("ascii", "replace").decode("ascii"), quote=True)
    story = [Paragraph(safe(title), styles["Title"]),
             Paragraph("LC Kavach · Synthetic demonstration data · Read-only report", styles["Normal"]),
             Spacer(1, 5*mm)]
    data = [[Paragraph("<b>" + safe(h) + "</b>", styles["BodyText"]) for h in headers]]
    if rows:
        data.extend([[Paragraph(safe(v), styles["BodyText"]) for v in row] for row in rows])
    else:
        empty_row = [Paragraph("No records available.", styles["BodyText"])] + [Paragraph("", styles["BodyText"])] * (len(headers) - 1)
        data.append(empty_row)
    table = Table(data, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef5")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#20364d")),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d4dde7")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(table)
    story.extend([Spacer(1, 4*mm),
                  Paragraph("This report is not an electrical safety assessment or a clearance to operate equipment.",
                            styles["Italic"])])
    doc.build(story)
    return out.getvalue()


def permits_pdf(db):
    rows = permit_history(db, 500)
    columns = ("id", "feeder_name", "section", "state", "holder", "crew_confirmed", "crew_required",
               "created_at", "updated_at")
    return _pdf("LC Kavach · Permit history", ["Permit", "Feeder", "Section", "State", "Holder",
                "Crew confirmed", "Crew required", "Created", "Updated"],
                [[row[k] for k in columns] for row in rows])


def audit_pdf(db):
    rows = audit_history(db, 1000)
    columns = ("id", "permit_id", "actor", "action", "from_state", "to_state", "created_at")
    return _pdf("LC Kavach · Audit history", ["Event", "Permit", "Actor", "Action", "From",
                "To", "Timestamp"], [[row[k] for k in columns] for row in rows])
