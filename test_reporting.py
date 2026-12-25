import os
import tempfile
import pytest
from auth import AuthStore, AuthError
import reporting

@pytest.fixture
def store():
    fd,path=tempfile.mkstemp();os.close(fd)
    s=AuthStore(path)
    s.set_pin('Demo Operator','123456')
    yield s
    os.unlink(path)

def test_empty_reporting_views(store):
    db=store._connect()
    try:
        assert reporting.permit_history(db)==[]
        assert len(reporting.audit_history(db))==1  # PIN setup is audited, permit_id is null
        assert reporting.report_summary(db)['permit_count']==0
        assert len(reporting.feeder_board(db))>=1
        assert 'permit_id' in reporting.permit_csv(db)
        assert 'event_id' in reporting.audit_csv(db)
    finally: db.close()

def test_operator_only_read_routes(store, monkeypatch):
    import app
    token=store.login('Demo Operator','123456')['token']
    monkeypatch.setattr(app,'store',store)
    assert app.permit_history(100,token)['items']==[]
    assert app.report_summary(token)['scope']=='SYNTHETIC_DEMO_ONLY'
    with pytest.raises(AuthError):
        app.permit_history(100,'bad-token')

def test_feeder_board_never_claims_charge_safety(store):
    db=store._connect()
    try:
        for row in reporting.feeder_board(db):
            assert row['charge_safety']=='NOT_ASSESSED_BY_THIS_PROTOTYPE'
    finally: db.close()


def test_feeder_board_counts_permits_not_joined_crew_rows(store):
    db=store._connect()
    try:
        feeder_id=db.execute("SELECT id FROM feeders ORDER BY id LIMIT 1").fetchone()[0]
        holder_id=db.execute("SELECT id FROM users WHERE role='lineman' LIMIT 1").fetchone()[0]
        crew_ids=[r[0] for r in db.execute("SELECT id FROM users WHERE role='crew' ORDER BY id LIMIT 3")]
        stamp='2026-12-25T10:00:00+00:00'
        permit_id=db.execute(
            "INSERT INTO permits(feeder_id,section,state,holder_id,created_at,updated_at) VALUES(?,5,'RETURNING',?,?,?)",
            (feeder_id,holder_id,stamp,stamp)).lastrowid
        db.executemany("INSERT INTO permit_crew(permit_id,user_id) VALUES(?,?)",
                       [(permit_id,uid) for uid in crew_ids])
        rows=reporting.feeder_board(db)
        row=next(x for x in rows if x['feeder_id']==feeder_id)
        assert row['open_permits']==1
        assert row['returning_permits']==1
        assert row['crew_confirmations_required']==3
        assert row['crew_confirmations_recorded']==0
    finally:
        db.close()
