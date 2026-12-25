"""Read-only permit history, feeder board and report projections.

All values are synthetic demonstration records. This module never changes permit state.
"""
import csv
import io
from store import LIVE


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
    result=[]
    for fid,name,open_count,returning,required,confirmed in rows:
        result.append(dict(feeder_id=fid, feeder_name=name, open_permits=open_count,
                           returning_permits=returning, crew_confirmations_required=required,
                           crew_confirmations_recorded=confirmed,
                           prototype_status="HAS_OPEN_PERMIT" if open_count else "NO_OPEN_PERMIT",
                           charge_safety="NOT_ASSESSED_BY_THIS_PROTOTYPE"))
    return result


def audit_history(db, limit=250):
    limit=max(1,min(int(limit),1000))
    rows=db.execute("SELECT id,permit_id,actor,action,from_state,to_state,created_at,detail FROM events ORDER BY id DESC LIMIT ?",(limit,)).fetchall()
    return [dict(id=r[0],permit_id=r[1],actor=r[2],action=r[3],from_state=r[4],to_state=r[5],created_at=r[6],
                 detail=r[7] if (str(r[3]).startswith("account_deactivation_blocked_") or str(r[3]).startswith("crew_assignment_")) else None) for r in rows]


def report_summary(db):
    total=db.execute("SELECT COUNT(*) FROM permits").fetchone()[0]
    states={r[0]:r[1] for r in db.execute("SELECT state,COUNT(*) FROM permits GROUP BY state")}
    events=db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    return {"permit_count":total,"permit_states":states,"audit_event_count":events,
            "open_permit_count":sum(v for k,v in states.items() if k in LIVE and k!="RETURNED"),
            "scope":"SYNTHETIC_DEMO_ONLY","electrical_safety_assessment":False}


def audit_csv(db):
    out=io.StringIO(newline="")
    writer=csv.writer(out)
    writer.writerow(["event_id","permit_id","actor","action","from_state","to_state","created_at"])
    for e in audit_history(db,1000):
        writer.writerow([e[k] for k in ("id","permit_id","actor","action","from_state","to_state","created_at")])
    return out.getvalue()


def permit_csv(db):
    out=io.StringIO(newline="")
    writer=csv.writer(out)
    writer.writerow(["permit_id","feeder_id","feeder_name","section","state","holder","created_at","updated_at","crew_required","crew_confirmed"])
    for p in permit_history(db,500):
        writer.writerow([p[k] for k in ("id","feeder_id","feeder_name","section","state","holder","created_at","updated_at","crew_required","crew_confirmed")])
    return out.getvalue()
