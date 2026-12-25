import sqlite3
import pytest
import auth

PINS={"Demo Lineman":"111222","Demo Operator":"333444","Ramesh":"555666","Suresh":"777888","Mahesh":"999000"}
ASK="feeder number two pole 5 ki LC kavali"

@pytest.fixture
def setup(tmp_path):
    s=auth.AuthStore(tmp_path/"crew.db")
    for n,p in PINS.items(): s.set_pin(n,p)
    def token(n): return s.login(n,PINS[n])["token"]
    return s,token

def start(s,token):
    s.voice_as(token("Demo Lineman"),ASK)
    s.voice_as(token("Demo Lineman"),"feeder 2 pole 5")

def ids(s,names):
    with sqlite3.connect(s.path) as db:
        return [db.execute("SELECT id FROM users WHERE name=?",(n,)).fetchone()[0] for n in names]

def test_operator_can_replace_roster_before_approval_and_audit_it(setup):
    s,t=setup;start(s,t);op=t("Demo Operator")
    chosen=ids(s,["Ramesh","Mahesh"])
    result=s.replace_permit_crew_as(op,chosen)
    assert {x["name"] for x in result["assigned"]}=={"Ramesh","Mahesh"}
    with sqlite3.connect(s.path) as db:
        assert db.execute("SELECT COUNT(*) FROM permit_crew WHERE permit_id=1").fetchone()[0]==2
        assert db.execute("SELECT action FROM events ORDER BY id DESC LIMIT 1").fetchone()[0]=="crew_assignment_updated"

def test_invalid_duplicate_and_noncrew_assignments_rejected(setup):
    s,t=setup;start(s,t);op=t("Demo Operator");r=ids(s,["Ramesh"])[0]
    with pytest.raises(auth.AuthError): s.replace_permit_crew_as(op,[r,r])
    operator=ids(s,["Demo Operator"])[0]
    with pytest.raises(auth.AuthError): s.replace_permit_crew_as(op,[operator])

def test_assignment_is_locked_after_approval(setup):
    s,t=setup;start(s,t);op=t("Demo Operator");s.decide_as(op,"approve")
    with pytest.raises(auth.AuthError): s.replace_permit_crew_as(op,ids(s,["Ramesh"]))
    assert s.status()["state"]=="ACTIVE"

def test_only_assigned_crew_can_confirm_and_every_assigned_member_required(setup):
    s,t=setup;start(s,t);op=t("Demo Operator")
    s.replace_permit_crew_as(op,ids(s,["Ramesh","Mahesh"]))
    s.decide_as(op,"approve");s.voice_as(t("Demo Lineman"),"LC return")
    with pytest.raises(auth.AuthError): s.clear_as(t("Suresh"))
    s.clear_as(t("Ramesh"))
    assert s.status()["state"]=="RETURNING"
    s.clear_as(t("Mahesh"))
    assert s.status()["state"]=="RETURNED"

def test_dynamic_crew_voice_confirmation_uses_assigned_roster(setup):
    s,t=setup;start(s,t);op=t("Demo Operator")
    s.replace_permit_crew_as(op,ids(s,["Ramesh","Mahesh"]))
    s.decide_as(op,"approve");s.voice_as(t("Demo Lineman"),"LC return")
    s.voice_as(t("Ramesh"),"Ramesh clear")
    assert s.status()["cleared"]==["Ramesh"]
    s.voice_as(t("Mahesh"),"Mahesh clear")
    assert s.status()["state"]=="RETURNED"

def test_inactive_crew_cannot_be_assigned(setup):
    s,t=setup;start(s,t);op=t("Demo Operator");mahesh=ids(s,["Mahesh"])[0]
    with sqlite3.connect(s.path) as db: db.execute("UPDATE users SET active=0 WHERE id=?",(mahesh,))
    with pytest.raises(auth.AuthError): s.replace_permit_crew_as(op,[mahesh])

def test_assignment_notifications_are_private(setup):
    s,t=setup;start(s,t);op=t("Demo Operator")
    s.replace_permit_crew_as(op,ids(s,["Ramesh","Mahesh"]))
    assert s.notifications_as(t("Ramesh"))["items"][0]["kind"]=="crew_assigned"
    assert s.notifications_as(t("Mahesh"))["items"][0]["kind"]=="crew_assigned"
    assert s.notifications_as(t("Suresh"))["items"][0]["kind"]=="crew_unassigned"
