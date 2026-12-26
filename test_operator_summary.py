import json
import logging
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app
import operator_summary
import security
from auth import AuthStore


class FakeClient:
    def __init__(self, content, finish_reason="stop"):
        self.content = content
        self.finish_reason = finish_reason
        self.chat = SimpleNamespace(completions_v2=self.complete)
        self.kwargs = None

    def complete(self, **kwargs):
        self.kwargs = kwargs
        return SimpleNamespace(choices=[SimpleNamespace(
            finish_reason=self.finish_reason,
            message=SimpleNamespace(content=self.content))])


def valid_payload():
    return {
        "headline": "Two permits remain in workflow",
        "workflow_summary": "Recorded states show two open permits. Dashboard records are not proof of field safety.",
        "recorded_observations": ["Two open permits are recorded."],
        "pending_items": ["One crew confirmation is not recorded."],
        "human_review_items": [],
    }


@pytest.fixture
def operator_env(tmp_path, monkeypatch):
    store = AuthStore(tmp_path / "operator-summary.db")
    store.set_pin("Demo Operator", "123456")
    token = store.login("Demo Operator", "123456")["token"]
    monkeypatch.setattr(app, "store", store)
    monkeypatch.setenv("LC_OPERATOR_AI_SUMMARY_ENABLED", "off")
    return store, {"Authorization": "Bearer " + token}


def test_summary_uses_105b_strict_schema_and_validates_output():
    fake = FakeClient(json.dumps(valid_payload()))
    result = operator_summary.summarize(fake, _snapshot("ACTIVE"))
    assert result.headline.startswith("Two permits")
    assert fake.kwargs["model"] == "sarvam-105b"
    assert fake.kwargs["response_format"]["json_schema"]["strict"] is True
    assert fake.kwargs["request_options"]["max_retries"] == 0


def test_grounding_rejection_exposes_only_allowlisted_diagnostic_code():
    payload = _summary_payload("Permit 101 is recorded as ACTIVE.")
    with pytest.raises(operator_summary.SummaryUnavailable) as caught:
        operator_summary.summarize(FakeClient(json.dumps(payload)), _snapshot("ACTIVE"))
    assert caught.value.category == "GROUNDING_REJECTION"
    assert caught.value.diagnostic_code == "SAFETY_DISCLAIMER_MISSING"


def test_summary_rejects_extra_fields():
    payload = valid_payload() | {"permit_decision": "approve"}
    with pytest.raises(operator_summary.SummaryUnavailable):
        operator_summary.summarize(FakeClient(json.dumps(payload)), "{}")


@pytest.mark.parametrize("finish", ["length", "content_filter"])
def test_summary_rejects_incomplete_provider_response(finish):
    with pytest.raises(operator_summary.SummaryUnavailable):
        operator_summary.summarize(FakeClient(json.dumps(valid_payload()), finish), "{}")


def test_summary_fails_closed_on_provider_error():
    class Broken:
        chat = SimpleNamespace(completions_v2=lambda **kwargs: (_ for _ in ()).throw(TimeoutError()))
    with pytest.raises(operator_summary.SummaryUnavailable):
        operator_summary.summarize(Broken(), "{}")


def test_summary_config_requires_operator_and_is_disabled_by_default(operator_env):
    store, headers = operator_env
    http = TestClient(app.app)
    assert http.get("/api/operator/ai-summary/config").status_code == 401
    assert http.get("/api/operator/ai-summary/config", headers=headers).json()["enabled"] is False
    assert http.post("/api/operator/ai-summary", headers=headers).status_code == 503


def test_summary_endpoint_is_read_only_and_returns_advisory_payload(operator_env, monkeypatch):
    store, headers = operator_env
    monkeypatch.setenv("LC_OPERATOR_AI_SUMMARY_ENABLED", "on")
    endpoint_snapshot = {
        "scope": "SYNTHETIC_DEMO_ONLY",
        "permit_count": 1,
        "permit_states": {"ACTIVE": 1},
        "open_permit_count": 1,
        "audit_event_count": 1,
        "feeders": [],
        "permits": [{
            "permit_id": 101, "feeder": "mango", "section": 5,
            "workflow_state": "ACTIVE", "assigned_crew_count": 1,
            "recorded_clear_confirmations": 0,
            "return_confirmations_missing": 0, "recorded_review_flag": None,
        }],
        "latest_audit_events": [],
    }
    fake_payload = _summary_payload(
        "Permit 101 is recorded as ACTIVE. Dashboard records are not proof of field safety."
    )
    fake = FakeClient(json.dumps(fake_payload))
    monkeypatch.setattr(app, "client", lambda: fake)
    monkeypatch.setattr(
        app, "_operator_summary_snapshot",
        lambda db: json.dumps(endpoint_snapshot),
    )
    db = store._connect()
    try:
        before = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    finally:
        db.close()
    response = TestClient(app.app).post("/api/operator/ai-summary", headers=headers)
    db = store._connect()
    try:
        after = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    finally:
        db.close()
    assert response.status_code == 200
    assert response.json()["advisory_only"] is True
    assert response.json()["electrical_safety_assessment"] is False
    assert before == after


def test_summary_endpoint_handles_client_initialization_failure(operator_env, monkeypatch):
    store, headers = operator_env
    monkeypatch.setenv("LC_OPERATOR_AI_SUMMARY_ENABLED", "on")
    monkeypatch.setattr(app, "client", lambda: (_ for _ in ()).throw(RuntimeError("SDK init failed")))
    response = TestClient(app.app).post("/api/operator/ai-summary", headers=headers)
    assert response.status_code == 503
    assert "temporarily unavailable" in response.json()["detail"]


def _summary_payload(workflow_summary, observations=None, pending=None, review=None):
    return {
        "headline": "Synthetic workflow summary",
        "workflow_summary": workflow_summary,
        "recorded_observations": observations or [],
        "pending_items": pending or [],
        "human_review_items": review or [],
    }


def _snapshot(state, **overrides):
    data = {
        "scope": "SYNTHETIC_DEMO_ONLY",
        "permit_count": 1,
        "permit_states": {state: 1},
        "open_permit_count": 1 if state in {"ACTIVE", "RETURNING"} else 0,
        "audit_event_count": 1,
        "feeders": [],
        "permits": [{
            "permit_id": 101,
            "feeder": "mango",
            "section": 5,
            "workflow_state": state,
            "assigned_crew_count": 3,
            "recorded_clear_confirmations": 0,
            "return_confirmations_missing": 0,
            "recorded_review_flag": (
                "RECORDED_MISMATCH_STATE" if state == "MISMATCH" else None
            ),
        }],
        "latest_audit_events": [{
            "permit_id": 101,
            "action": "permit_activated",
            "from_state": "PENDING",
            "to_state": state,
            "created_at": "2026-12-26T10:00:00+05:30",
        }],
    }
    data.update(overrides)
    return json.dumps(data)


def test_summary_rejects_return_confirmation_claim_for_active_permit():
    snapshot = _snapshot("ACTIVE")
    payload = _summary_payload(
        "Permit 101 is active. Dashboard records are not proof of field safety.",
        observations=["No recorded return confirmations for permit 101."],
    )
    with pytest.raises(operator_summary.SummaryUnavailable):
        operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)


def test_summary_rejects_date_not_present_in_snapshot():
    snapshot = _snapshot("ACTIVE")
    payload = _summary_payload(
        "Permit 101 is active on 2026-10-26. Dashboard records are not proof of field safety."
    )
    with pytest.raises(operator_summary.SummaryUnavailable):
        operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)


def test_summary_rejects_invented_timestamp_inconsistency():
    snapshot = _snapshot("ACTIVE")
    payload = _summary_payload(
        "An inconsistency exists between identical timestamps. "
        "Dashboard records are not proof of field safety."
    )
    with pytest.raises(operator_summary.SummaryUnavailable):
        operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)


def test_summary_rejects_null_review_flag_as_missing_data():
    snapshot = _snapshot("ACTIVE")
    payload = _summary_payload(
        "Permit 101 is active. Dashboard records are not proof of field safety.",
        review=["The permit has no recorded_review_flag value."],
    )
    with pytest.raises(operator_summary.SummaryUnavailable):
        operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)


def test_summary_requires_exact_returning_confirmation_count():
    snapshot = _snapshot(
        "RETURNING",
        permits=[{
            "permit_id": 101, "feeder": "mango", "section": 5,
            "workflow_state": "RETURNING", "assigned_crew_count": 3,
            "recorded_clear_confirmations": 1,
            "return_confirmations_missing": 2, "recorded_review_flag": None,
        }],
    )
    payload = _summary_payload(
        "Permit 101 is returning. Dashboard records are not proof of field safety.",
        pending=["Two crew confirmations are missing."],
    )
    with pytest.raises(operator_summary.SummaryUnavailable):
        operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)


def test_summary_accepts_exact_returning_confirmation_count():
    snapshot = _snapshot(
        "RETURNING",
        permits=[{
            "permit_id": 101, "feeder": "mango", "section": 5,
            "workflow_state": "RETURNING", "assigned_crew_count": 3,
            "recorded_clear_confirmations": 1,
            "return_confirmations_missing": 2, "recorded_review_flag": None,
        }],
    )
    payload = _summary_payload(
        "Permit 101 is returning. Dashboard records are not proof of field safety.",
        pending=["2 crew confirmations are missing."],
    )
    result = operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)
    assert result.pending_items == ["2 crew confirmations are missing."]


def test_summary_requires_mismatch_in_human_review():
    """Direct grounding validator must still enforce MISMATCH_NOT_SURFACED on raw output."""
    snapshot = _snapshot("MISMATCH")
    payload = _summary_payload(
        "Permit 101 is in MISMATCH state. Dashboard records are not proof of field safety."
    )
    raw = operator_summary.OperatorSummary.model_validate(payload)
    with pytest.raises(ValueError, match="recorded mismatch must be surfaced for human review"):
        operator_summary._validate_grounding(raw, snapshot)


def _mismatch_permit(permit_id):
    return {
        "permit_id": permit_id,
        "feeder": "mango",
        "section": 5,
        "workflow_state": "MISMATCH",
        "assigned_crew_count": 3,
        "recorded_clear_confirmations": 0,
        "return_confirmations_missing": 0,
        "recorded_review_flag": "RECORDED_MISMATCH_STATE",
    }


def _multi_mismatch_snapshot(permit_ids, extra_total=0):
    return json.dumps({
        "scope": "SYNTHETIC_DEMO_ONLY",
        "permit_count": len(permit_ids) + extra_total,
        "permit_states": {"MISMATCH": len(permit_ids) + extra_total},
        "open_permit_count": 0,
        "audit_event_count": 1,
        "feeders": [],
        "permits": [_mismatch_permit(pid) for pid in permit_ids],
        "latest_audit_events": [],
    })


def test_summary_inserts_deterministic_finding_when_ai_omits_mismatch():
    snapshot = _snapshot("MISMATCH")
    payload = _summary_payload(
        "Synthetic workflow overview. Dashboard records are not proof of field safety."
    )
    result = operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)
    assert result.human_review_items == [
        "Permit #101 has a recorded MISMATCH workflow state and requires "
        "human review of the recorded workflow information."
    ]


def test_summary_does_not_duplicate_mismatch_already_reported_by_ai():
    snapshot = _snapshot("MISMATCH")
    existing = "Permit #101 has a recorded MISMATCH state."
    payload = _summary_payload(
        "Permit 101 is recorded as MISMATCH. Dashboard records are not proof of field safety.",
        review=[existing],
    )
    result = operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)
    assert result.human_review_items == [existing]


def test_summary_upgrades_permit_review_item_missing_mismatch_word_without_duplicating():
    snapshot = _snapshot("MISMATCH")
    payload = _summary_payload(
        "Synthetic summary. Dashboard records are not proof of field safety.",
        review=["Permit #101 requires operator verification."],
    )
    result = operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)
    assert len(result.human_review_items) == 1
    assert "Permit #101" in result.human_review_items[0]
    assert "MISMATCH" in result.human_review_items[0]


def test_summary_surfaces_multiple_mismatch_permits_individually():
    snapshot = _multi_mismatch_snapshot([101, 102, 103])
    payload = _summary_payload(
        "Three permits recorded. Dashboard records are not proof of field safety.",
        review=["Permit #102 has a recorded MISMATCH state."],
    )
    result = operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)
    assert len(result.human_review_items) == 3
    for pid in (101, 102, 103):
        matches = [item for item in result.human_review_items if f"Permit #{pid}" in item]
        assert len(matches) == 1
        assert "mismatch" in matches[0].casefold()


def test_summary_does_not_invent_mismatch_when_none_recorded():
    snapshot = _snapshot("ACTIVE")
    payload = _summary_payload(
        "Permit 101 is active. Dashboard records are not proof of field safety."
    )
    result = operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)
    assert result.human_review_items == []
    assert "mismatch" not in json.dumps(result.model_dump()).casefold()


def test_summary_handles_more_than_eight_mismatch_permits_explicitly():
    snapshot = _multi_mismatch_snapshot(list(range(101, 111)))
    payload = _summary_payload(
        "Ten permits recorded. Dashboard records are not proof of field safety."
    )
    result = operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)
    assert len(result.human_review_items) == 8
    for pid in range(101, 108):
        assert any(f"Permit #{pid}" in item for item in result.human_review_items)
    overflow = result.human_review_items[-1]
    assert "Additional 3 recorded MISMATCH permit(s)" in overflow
    assert "total 10" in overflow
    assert "not listed individually" in overflow


def test_summary_handles_unsampled_mismatch_permits_outside_snapshot_window():
    snapshot = _multi_mismatch_snapshot([101], extra_total=2)
    payload = _summary_payload(
        "Three MISMATCH permits recorded. Dashboard records are not proof of field safety."
    )
    result = operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)
    assert len(result.human_review_items) == 2
    assert any("Permit #101" in item for item in result.human_review_items)
    assert "Additional 2 recorded MISMATCH permit(s) (total 3)" in result.human_review_items[-1]


def test_summary_endpoint_mismatch_is_read_only_and_advisory(operator_env, monkeypatch):
    store, headers = operator_env
    monkeypatch.setenv("LC_OPERATOR_AI_SUMMARY_ENABLED", "on")
    endpoint_snapshot = json.loads(_snapshot("MISMATCH"))
    fake = FakeClient(json.dumps(_summary_payload(
        "Synthetic overview. Dashboard records are not proof of field safety."
    )))
    monkeypatch.setattr(app, "client", lambda: fake)
    monkeypatch.setattr(app, "_operator_summary_snapshot", lambda db: json.dumps(endpoint_snapshot))
    db = store._connect()
    try:
        before_events = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        before_permits = db.execute("SELECT COUNT(*) FROM permits").fetchone()[0]
    finally:
        db.close()
    response = TestClient(app.app).post("/api/operator/ai-summary", headers=headers)
    db = store._connect()
    try:
        after_events = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        after_permits = db.execute("SELECT COUNT(*) FROM permits").fetchone()[0]
    finally:
        db.close()
    assert response.status_code == 200
    body = response.json()
    assert body["advisory_only"] is True
    assert body["electrical_safety_assessment"] is False
    assert any("Permit #101" in item and "MISMATCH" in item for item in body["summary"]["human_review_items"])
    assert before_events == after_events
    assert before_permits == after_permits


def test_summary_requires_zero_counts_for_empty_snapshot():
    snapshot = json.dumps({
        "scope": "SYNTHETIC_DEMO_ONLY", "permit_count": 0,
        "permit_states": {}, "open_permit_count": 0, "audit_event_count": 0,
        "feeders": [], "permits": [], "latest_audit_events": [],
    })
    payload = _summary_payload(
        "This synthetic demo has no recorded permits and no recorded audit events. "
        "Dashboard records are not proof of field safety."
    )
    result = operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)
    assert result.recorded_observations == []


def test_summary_requires_empty_snapshot_counts_to_be_explicit():
    snapshot = json.dumps({
        "scope": "SYNTHETIC_DEMO_ONLY", "permit_count": 0,
        "permit_states": {}, "open_permit_count": 0, "audit_event_count": 0,
        "feeders": [], "permits": [], "latest_audit_events": [],
    })
    payload = _summary_payload(
        "The workflow is a synthetic demo. Dashboard records are not proof of field safety."
    )
    with pytest.raises(operator_summary.SummaryUnavailable):
        operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)


def test_summary_system_prompt_preserves_operator_safety_boundaries():
    prompt = operator_summary.SYSTEM.lower()
    for required in (
        "report only facts explicitly present",
        "do not infer electrical safety",
        "never recommend approval",
        "human review items",
        "dashboard records are not proof of field safety",
        "preserve every date exactly as supplied",
        "a zero clear-confirmation count",
        "calculate the total missing crew confirmations",
        "never calculate missing confirmations for other states",
    ):
        assert required in prompt


def test_operator_snapshot_includes_sanitized_permit_and_return_confirmation_details(operator_env):
    store, _ = operator_env
    db = store._connect()
    try:
        feeder_id = db.execute(
            "SELECT id FROM feeders WHERE name='mango'"
        ).fetchone()[0]
        db.execute("INSERT INTO users(name,role) VALUES('Synthetic Lineman','lineman')")
        holder_id = db.execute(
            "SELECT id FROM users WHERE name='Synthetic Lineman'"
        ).fetchone()[0]
        db.execute("INSERT INTO users(name,role) VALUES('Snapshot Crew One','crew')")
        crew_one_id = db.execute(
            "SELECT id FROM users WHERE name='Snapshot Crew One'"
        ).fetchone()[0]
        db.execute("INSERT INTO users(name,role) VALUES('Snapshot Crew Two','crew')")
        crew_two_id = db.execute(
            "SELECT id FROM users WHERE name='Snapshot Crew Two'"
        ).fetchone()[0]
        permit_id = db.execute(
            "INSERT INTO permits(feeder_id,section,state,holder_id,created_at,updated_at) "
            "VALUES(?,5,'RETURNING',?,'2026-12-25T10:00:00+00:00','2026-12-25T10:01:00+00:00')",
            (feeder_id, holder_id),
        ).lastrowid
        db.execute(
            "INSERT INTO permit_crew(permit_id,user_id,cleared_at) "
            "VALUES(?,?,'2026-12-25T10:01:00+00:00')",
            (permit_id, crew_one_id),
        )
        db.execute(
            "INSERT INTO permit_crew(permit_id,user_id,cleared_at) VALUES(?,?,NULL)",
            (permit_id, crew_two_id),
        )
        snapshot = json.loads(app._operator_summary_snapshot(db))
    finally:
        db.close()
    permit = snapshot["permits"][0]
    assert permit == {
        "permit_id": permit_id,
        "feeder": "mango",
        "section": 5,
        "workflow_state": "RETURNING",
        "assigned_crew_count": 2,
        "recorded_clear_confirmations": 1,
        "return_confirmations_missing": 1,
        "recorded_review_flag": None,
    }
    serialized = json.dumps(snapshot)
    assert "Synthetic Lineman" not in serialized
    assert "Crew One" not in serialized
    assert "transcript" not in serialized.lower()


def test_operator_snapshot_does_not_label_active_crew_gaps_as_return_gaps(operator_env):
    store, _ = operator_env
    db = store._connect()
    try:
        feeder_id = db.execute(
            "SELECT id FROM feeders WHERE name='mango'"
        ).fetchone()[0]
        db.execute("INSERT INTO users(name,role) VALUES('Synthetic Lineman','lineman')")
        holder_id = db.execute(
            "SELECT id FROM users WHERE name='Synthetic Lineman'"
        ).fetchone()[0]
        db.execute("INSERT INTO users(name,role) VALUES('Snapshot Crew One','crew')")
        crew_one_id = db.execute(
            "SELECT id FROM users WHERE name='Snapshot Crew One'"
        ).fetchone()[0]
        permit_id = db.execute(
            "INSERT INTO permits(feeder_id,section,state,holder_id,created_at,updated_at) "
            "VALUES(?,5,'ACTIVE',?,'2026-12-25T10:00:00+00:00','2026-12-25T10:01:00+00:00')",
            (feeder_id, holder_id),
        ).lastrowid
        db.execute(
            "INSERT INTO permit_crew(permit_id,user_id,cleared_at) VALUES(?,?,NULL)",
            (permit_id, crew_one_id),
        )
        snapshot = json.loads(app._operator_summary_snapshot(db))
    finally:
        db.close()
    permit = snapshot["permits"][0]
    assert permit["workflow_state"] == "ACTIVE"
    assert permit["return_confirmations_missing"] == 0
    assert permit["assigned_crew_count"] == 1
    assert permit["recorded_clear_confirmations"] == 0


def test_operator_snapshot_empty_database_reports_no_permits(operator_env):
    store, _ = operator_env
    db = store._connect()
    try:
        snapshot = json.loads(app._operator_summary_snapshot(db))
    finally:
        db.close()
    assert snapshot["permit_count"] == 0
    assert snapshot["permits"] == []
    assert snapshot["permit_states"] == {}


def test_operator_snapshot_marks_mismatch_for_human_review_without_inventing_a_cause(operator_env):
    store, _ = operator_env
    db = store._connect()
    try:
        feeder_id = db.execute(
            "SELECT id FROM feeders WHERE name='mango'"
        ).fetchone()[0]
        db.execute("INSERT INTO users(name,role) VALUES('Mismatch Test Lineman','lineman')")
        holder_id = db.execute(
            "SELECT id FROM users WHERE name='Mismatch Test Lineman'"
        ).fetchone()[0]
        permit_id = db.execute(
            "INSERT INTO permits(feeder_id,section,state,holder_id,created_at,updated_at) "
            "VALUES(?,5,'MISMATCH',?,'2026-12-25T10:00:00+00:00','2026-12-25T10:01:00+00:00')",
            (feeder_id, holder_id),
        ).lastrowid
        snapshot = json.loads(app._operator_summary_snapshot(db))
    finally:
        db.close()
    permit = next(item for item in snapshot["permits"] if item["permit_id"] == permit_id)
    assert permit["workflow_state"] == "MISMATCH"
    assert permit["recorded_review_flag"] == "RECORDED_MISMATCH_STATE"
    assert permit["return_confirmations_missing"] == 0
    assert set(permit) == {
        "permit_id", "feeder", "section", "workflow_state",
        "assigned_crew_count", "recorded_clear_confirmations",
        "return_confirmations_missing", "recorded_review_flag",
    }

def test_summary_rejects_duplicate_mismatch_review_items_for_same_permit():
    snapshot = _snapshot("MISMATCH")

    payload = _summary_payload(
        "Permit 101 has a recorded mismatch. "
        "Dashboard records are not proof of field safety.",
        review=[
            "Permit 101 has a recorded MISMATCH state.",
            "Permit 101 is also recorded with a mismatch review flag.",
        ],
    )

    with pytest.raises(operator_summary.SummaryUnavailable):
        operator_summary.summarize(
            FakeClient(json.dumps(payload)),
            snapshot,
        )

@pytest.mark.parametrize(
    ("client", "snapshot", "expected_category"),
    [
        (
            type("BrokenClient", (), {
                "chat": SimpleNamespace(
                    completions_v2=lambda **kwargs: (_ for _ in ()).throw(
                        TimeoutError("private provider detail")
                    )
                )
            })(),
            "{}",
            "PROVIDER_ERROR",
        ),
        (
            FakeClient(json.dumps(valid_payload()), finish_reason="length"),
            "{}",
            "INCOMPLETE_RESPONSE",
        ),
        (
            FakeClient("{invalid-json"),
            "{}",
            "SCHEMA_ERROR",
        ),
        (
            FakeClient(json.dumps(_summary_payload(
                "A recorded inconsistency exists. "
                "Dashboard records are not proof of field safety."
            ))),
            _snapshot("ACTIVE"),
            "GROUNDING_REJECTION",
        ),
    ],
)
def test_operator_summary_diagnostic_categories(client, snapshot, expected_category):
    with pytest.raises(operator_summary.SummaryUnavailable) as caught:
        operator_summary.summarize(client, snapshot)

    assert caught.value.category == expected_category
    assert "temporarily unavailable" in str(caught.value)
    assert "private provider detail" not in str(caught.value)


def test_operator_summary_safe_logger_omits_exception_messages_and_causes(
    caplog, monkeypatch
):
    monkeypatch.setenv("SARVAM_API_KEY", "test-secret-api-key")

    error = operator_summary.SummaryUnavailable("PROVIDER_ERROR")
    error.__cause__ = RuntimeError(
        "test-secret-api-key private transcript and crew details"
    )

    with caplog.at_level(logging.ERROR, "lckavach"):
        security.log_operator_summary_error("operator_summary", error)

    assert "PROVIDER_ERROR" in caplog.text
    assert "RuntimeError" in caplog.text
    assert "test-secret-api-key" not in caplog.text
    assert "private transcript" not in caplog.text
    assert "crew details" not in caplog.text


def test_operator_summary_safe_logger_rejects_unknown_category(caplog):
    error = operator_summary.SummaryUnavailable("UNTRUSTED_CATEGORY")

    with caplog.at_level(logging.ERROR, "lckavach"):
        security.log_operator_summary_error("operator_summary", error)

    assert "UNKNOWN_ERROR" in caplog.text
    assert "UNTRUSTED_CATEGORY" not in caplog.text


def test_snapshot_validator_accepts_valid_active_snapshot():
    import json
    data = json.loads(_snapshot("ACTIVE"))
    operator_summary._validate_snapshot(data)


def test_snapshot_validator_allows_audit_events_without_permits():
    import json
    data = json.loads(_snapshot("ACTIVE"))
    data["permit_count"] = 0
    data["permit_states"] = {}
    data["open_permit_count"] = 0
    data["permits"] = []
    # Audit events can exist independently of permit records.
    data["audit_event_count"] = 1
    operator_summary._validate_snapshot(data)


def test_snapshot_validator_rejects_inconsistent_state_totals():
    import json
    data = json.loads(_snapshot("ACTIVE"))
    data["permit_states"] = {"ACTIVE": 2}
    try:
        operator_summary._validate_snapshot(data)
    except ValueError:
        pass
    else:
        raise AssertionError("inconsistent state totals were accepted")


def test_snapshot_validator_rejects_missing_confirmations_on_active_permit():
    import json
    data = json.loads(_snapshot("ACTIVE"))
    data["permits"][0]["return_confirmations_missing"] = 1
    try:
        operator_summary._validate_snapshot(data)
    except ValueError:
        pass
    else:
        raise AssertionError("ACTIVE permit was incorrectly given return gaps")


def _mixed_snapshot(permits):
    states = {}
    for p in permits:
        states[p["workflow_state"]] = states.get(p["workflow_state"], 0) + 1
    open_count = sum(
        states.get(st, 0) for st in ("READBACK", "APPROVAL", "ACTIVE", "RETURNING")
    )
    return json.dumps({
        "scope": "SYNTHETIC_DEMO_ONLY",
        "permit_count": len(permits),
        "permit_states": states,
        "open_permit_count": open_count,
        "audit_event_count": len(permits),
        "feeders": [],
        "permits": permits,
        "latest_audit_events": [],
    })


def test_classification_removes_mismatch_and_flag_from_pending_and_keeps_in_review():
    snapshot = _mixed_snapshot([
        {
            "permit_id": 6, "feeder": "mango", "section": 5, "workflow_state": "ACTIVE",
            "assigned_crew_count": 3, "recorded_clear_confirmations": 0,
            "return_confirmations_missing": 0, "recorded_review_flag": None,
        },
        _mismatch_permit(1),
    ])
    payload = _summary_payload(
        "Permit 6 is ACTIVE and permit 1 is in MISMATCH state. "
        "Dashboard records are not proof of field safety.",
        observations=[
            "No line clear confirmations recorded for permit 6 in state ACTIVE.",
            "No line clear confirmations recorded for permit 1 in state MISMATCH.",
        ],
        pending=[
            "Permit 1 is in state MISMATCH with recorded_review_flag RECORDED_MISMATCH_STATE.",
        ],
        review=[
            "Permit 1 is in state MISMATCH with recorded_review_flag RECORDED_MISMATCH_STATE.",
        ],
    )
    result = operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)
    assert result.recorded_observations == [
        "Permit #6 is recorded in ACTIVE state.",
        "Permit #1 is recorded in MISMATCH state.",
    ]
    assert result.pending_items == []
    assert len(result.human_review_items) == 1
    assert "Permit 1" in result.human_review_items[0]
    assert "MISMATCH" in result.human_review_items[0]


def test_direct_grounding_validator_rejects_mismatch_in_pending_items():
    snapshot = _snapshot("MISMATCH")
    raw = operator_summary.OperatorSummary.model_validate(_summary_payload(
        "Permit 101 is recorded as MISMATCH. Dashboard records are not proof of field safety.",
        pending=["Permit 101 is in state MISMATCH with recorded_review_flag RECORDED_MISMATCH_STATE."],
        review=["Permit #101 has a recorded MISMATCH state."],
    ))
    with pytest.raises(ValueError, match="pending workflow items"):
        operator_summary._validate_grounding(raw, snapshot)


def test_classification_drops_false_zero_confirmation_pending_item_for_active_and_mismatch():
    snapshot = _mixed_snapshot([
        {
            "permit_id": 6, "feeder": "mango", "section": 5, "workflow_state": "ACTIVE",
            "assigned_crew_count": 3, "recorded_clear_confirmations": 0,
            "return_confirmations_missing": 0, "recorded_review_flag": None,
        },
        _mismatch_permit(1),
    ])
    payload = _summary_payload(
        "Two permits recorded. Dashboard records are not proof of field safety.",
        observations=["Permit #6 is recorded in ACTIVE state."],
        pending=[
            "No line clear confirmations recorded for permit 6.",
            "Permit 1 has zero confirmations recorded.",
        ],
        review=[],
    )
    result = operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)
    assert result.pending_items == []
    assert result.human_review_items == [
        "Permit #1 has a recorded MISMATCH workflow state and requires "
        "human review of the recorded workflow information."
    ]


def test_classification_moves_misplaced_returning_pending_item_out_of_human_review():
    snapshot = _mixed_snapshot([
        {
            "permit_id": 5, "feeder": "lotus", "section": 2, "workflow_state": "RETURNING",
            "assigned_crew_count": 3, "recorded_clear_confirmations": 1,
            "return_confirmations_missing": 2, "recorded_review_flag": None,
        },
    ])
    payload = _summary_payload(
        "Permit 5 is RETURNING with 2 missing confirmations. "
        "Dashboard records are not proof of field safety.",
        observations=["Permit #5 is recorded in RETURNING state."],
        pending=[],
        review=["Permit #5 has 2 missing crew return confirmations."],
    )
    result = operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)
    assert result.human_review_items == []
    assert result.pending_items == ["Permit #5 has 2 missing crew return confirmations."]


def test_classification_returning_with_zero_missing_emits_no_false_pending():
    snapshot = _mixed_snapshot([
        {
            "permit_id": 8, "feeder": "temple", "section": 3, "workflow_state": "RETURNING",
            "assigned_crew_count": 2, "recorded_clear_confirmations": 2,
            "return_confirmations_missing": 0, "recorded_review_flag": None,
        },
    ])
    payload = _summary_payload(
        "Permit 8 is RETURNING. Dashboard records are not proof of field safety.",
        observations=["No confirmations missing for permit 8."],
        pending=["Permit 8 has 0 missing confirmations."],
        review=[],
    )
    result = operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)
    assert result.recorded_observations == ["Permit #8 is recorded in RETURNING state."]
    assert result.pending_items == []
    assert result.human_review_items == []


def test_classification_surfaces_multiple_returning_totals_when_omitted_by_ai():
    snapshot = _mixed_snapshot([
        {
            "permit_id": 5, "feeder": "lotus", "section": 2, "workflow_state": "RETURNING",
            "assigned_crew_count": 3, "recorded_clear_confirmations": 1,
            "return_confirmations_missing": 2, "recorded_review_flag": None,
        },
        {
            "permit_id": 6, "feeder": "mango", "section": 4, "workflow_state": "RETURNING",
            "assigned_crew_count": 2, "recorded_clear_confirmations": 1,
            "return_confirmations_missing": 1, "recorded_review_flag": None,
        },
    ])
    payload = _summary_payload(
        "Two RETURNING permits are recorded. Dashboard records are not proof of field safety.",
        observations=["Permit #5 is recorded in RETURNING state.", "Permit #6 is recorded in RETURNING state."],
        pending=[],
        review=[],
    )
    result = operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)
    assert result.human_review_items == []
    assert any("Permit #5" in item and "2 missing" in item for item in result.pending_items)
    assert any("Permit #6" in item and "1 missing" in item for item in result.pending_items)
    assert any("3" in item for item in result.pending_items)


def test_classification_mixed_mismatch_and_returning_stay_in_separate_sections():
    snapshot = _mixed_snapshot([
        _mismatch_permit(1),
        {
            "permit_id": 2, "feeder": "mango", "section": 5, "workflow_state": "ACTIVE",
            "assigned_crew_count": 3, "recorded_clear_confirmations": 0,
            "return_confirmations_missing": 0, "recorded_review_flag": None,
        },
        {
            "permit_id": 3, "feeder": "lotus", "section": 4, "workflow_state": "RETURNING",
            "assigned_crew_count": 3, "recorded_clear_confirmations": 1,
            "return_confirmations_missing": 2, "recorded_review_flag": None,
        },
    ])
    payload = _summary_payload(
        "Three permits recorded across MISMATCH, ACTIVE, and RETURNING states. "
        "Dashboard records are not proof of field safety.",
        observations=[
            "No line clear confirmations recorded for permit 2 in state ACTIVE.",
            "No line clear confirmations recorded for permit 1 in state MISMATCH.",
        ],
        pending=[
            "Permit 1 is in state MISMATCH with recorded_review_flag RECORDED_MISMATCH_STATE.",
            "Permit 3 (RETURNING) has 2 missing crew return confirmations.",
        ],
        review=["Permit #1 has a recorded MISMATCH state."],
    )
    result = operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)
    assert result.recorded_observations == [
        "Permit #2 is recorded in ACTIVE state.",
        "Permit #1 is recorded in MISMATCH state.",
    ]
    assert result.pending_items == [
        "Permit 3 (RETURNING) has 2 missing crew return confirmations."
    ]
    assert result.human_review_items == ["Permit #1 has a recorded MISMATCH state."]


def test_classification_drops_fabricated_permit_id_and_wrong_readback_wait():
    snapshot = _mixed_snapshot([
        {
            "permit_id": 5, "feeder": "temple", "section": 3, "workflow_state": "RETURNING",
            "assigned_crew_count": 3, "recorded_clear_confirmations": 1,
            "return_confirmations_missing": 2, "recorded_review_flag": None,
        },
    ])
    payload = _summary_payload(
        "Permit 5 is RETURNING. Dashboard records are not proof of field safety.",
        observations=[
            "Permit #5 is recorded in RETURNING state.",
            "Permit #3 has 1 recorded clear confirmation.",
        ],
        pending=[
            "Permit #5 is awaiting operator read-back/decision for RETURNING stage.",
            "Permit #5 (RETURNING) has 2 missing crew return confirmations.",
        ],
        review=[],
    )
    payload["headline"] = "Permit #5 is in RETURNING state and awaiting read-back."
    result = operator_summary.summarize(FakeClient(json.dumps(payload)), snapshot)
    assert "read-back" not in result.headline.casefold()
    assert result.recorded_observations == ["Permit #5 is recorded in RETURNING state."]
    assert result.pending_items == [
        "Permit #5 (RETURNING) has 2 missing crew return confirmations."
    ]
    assert result.human_review_items == []
