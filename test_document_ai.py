import io
import sqlite3
import struct
import zlib
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app as web
import auth
import document_ai
import rules
import security

PINS = {
    "Demo Lineman": "111222",
    "Demo Operator": "333444",
    "Ramesh": "555666",
    "Suresh": "777888",
    "Mahesh": "999000",
}


def make_png(width=4, height=4):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = b"\x00" + b"\xff\x00\x00" * width
    idat = zlib.compress(raw * height)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def make_jpeg():
    return b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"


def make_pdf(pages=1, extra=b""):
    body = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
    kids = b" ".join(f"{i + 3} 0 R".encode() for i in range(pages))
    body += b"2 0 obj\n<< /Type /Pages /Kids [" + kids + b"] /Count " + str(pages).encode() + b" >>\nendobj\n"
    for i in range(pages):
        body += f"{i + 3} 0 obj\n<< /Type /Page /Parent 2 0 R >>\nendobj\n".encode()
    body += extra
    body += b"\n%%EOF\n"
    return body


def make_extract_result(fields=None, confidences=None, status="completed", pages_total=1, extra_fields=None):
    data = {
        "feeder": "Mango (Feeder 2)",
        "section": "Pole 5",
        "permit_date": "2026-12-27",
        "time_window": "09:00 - 11:00",
        "work_description": "Synthetic insulator inspection",
        "crew_names": ["Mahesh", "Ramesh", "Suresh"],
    }
    if fields:
        data.update(fields)
    if extra_fields:
        data.update(extra_fields)
    annotations = {}
    for k in document_ai.ALL_FIELDS:
        c = 0.96 if confidences is None else confidences.get(k, 0.96)
        if c is not None:
            annotations[k] = {"confidence": c, "sources": [{"page_num": 1}]}
    return SimpleNamespace(
        type="extract",
        job_id="job-123",
        status=status,
        usage=SimpleNamespace(pages_total=pages_total),
        result=data,
        annotations=annotations,
    )


class FakeDocAiClient:
    def __init__(self, results=None, statuses=None, start_error=None, status_error=None, results_error=None):
        self.calls = []
        self._statuses = list(statuses or ["processing", "completed"])
        self._results = results if results is not None else make_extract_result()
        self._start_error = start_error
        self._status_error = status_error
        self._results_error = results_error
        self.doc_ai = SimpleNamespace(
            extract=self._extract,
            get_status=self._get_status,
            get_results=self._get_results,
        )

    def _extract(self, **kwargs):
        self.calls.append(("extract", kwargs))
        if self._start_error:
            raise self._start_error
        return SimpleNamespace(job_id="job-synthetic-001", status="queued")

    def _get_status(self, **kwargs):
        self.calls.append(("status", kwargs))
        if self._status_error:
            raise self._status_error
        st = self._statuses.pop(0) if self._statuses else "completed"
        return SimpleNamespace(job_id=kwargs["job_id"], status=st)

    def _get_results(self, **kwargs):
        self.calls.append(("results", kwargs))
        if self._results_error:
            raise self._results_error
        return self._results


@pytest.fixture
def env(tmp_path, monkeypatch):
    store = auth.AuthStore(tmp_path / "docai.db")
    for name, pin in PINS.items():
        store.set_pin(name, pin)
    monkeypatch.setattr(web, "store", store)
    monkeypatch.delenv("LC_DOCUMENT_AI_ENABLED", raising=False)
    monkeypatch.setenv("RATE_DOCUMENT_PER_MIN", "10")
    web.limiter.hits.clear()
    http = TestClient(web.app)

    def headers(name):
        return {"Authorization": "Bearer " + store.login(name, PINS[name])["token"]}

    def seed_permit(feeder_id=2, section=5, target_state="APPROVAL"):
        with store._tx() as db:
            t = datetime.now(timezone.utc).isoformat()
            holder_id = db.execute("SELECT id FROM users WHERE name='Demo Lineman'").fetchone()[0]
            cur = db.execute(
                "INSERT INTO permits (feeder_id,section,state,holder_id,created_at,updated_at) "
                "VALUES (?,?,?,?,?,?)",
                (feeder_id, section, target_state, holder_id, t, t),
            )
            pid = cur.lastrowid
            for cname in ("Mahesh", "Ramesh", "Suresh"):
                uid = db.execute("SELECT id FROM users WHERE name=?", (cname,)).fetchone()[0]
                db.execute("INSERT INTO permit_crew (permit_id,user_id) VALUES (?,?)", (pid, uid))
            return pid

    return store, http, headers, seed_permit


# --- Auth, config, and feature flag ---

def test_document_ai_config_and_samples_require_operator(env):
    _, http, headers, _ = env
    assert http.get("/api/operator/document-ai/config").status_code == 401
    assert http.get("/api/operator/document-ai/config", headers=headers("Demo Lineman")).status_code == 403
    assert http.get("/api/operator/document-ai/config", headers=headers("Ramesh")).status_code == 403

    cfg = http.get("/api/operator/document-ai/config", headers=headers("Demo Operator"))
    assert cfg.status_code == 200
    body = cfg.json()
    assert body["enabled"] is False
    assert body["model"] == "sarvam-vision-v1"
    assert body["max_bytes"] == 5000000
    assert body["max_pages"] == 5
    assert body["accepted_types"] == [".jpeg", ".jpg", ".pdf", ".png"]
    assert body["scope"] == "SYNTHETIC_DEMO_ONLY"

    assert http.get("/api/operator/document-ai/sample/matching").status_code == 401
    assert http.get("/api/operator/document-ai/sample/matching", headers=headers("Demo Lineman")).status_code == 403
    assert http.get("/api/operator/document-ai/sample/invalid", headers=headers("Demo Operator")).status_code == 404


def test_document_check_rejects_unauthenticated_and_non_operator(env):
    _, http, headers, _ = env
    pdf = make_pdf(1)
    assert http.post("/api/operator/document-check", files={"file": ("permit.pdf", pdf, "application/pdf")}).status_code == 401
    assert http.post(
        "/api/operator/document-check",
        headers=headers("Demo Lineman"),
        files={"file": ("permit.pdf", pdf, "application/pdf")},
    ).status_code == 403
    assert http.post(
        "/api/operator/document-check",
        headers=headers("Suresh"),
        files={"file": ("permit.pdf", pdf, "application/pdf")},
    ).status_code == 403


def test_disabled_flag_returns_503_without_calling_provider(env, monkeypatch):
    _, http, headers, _ = env
    monkeypatch.setenv("LC_DOCUMENT_AI_ENABLED", "off")
    monkeypatch.setattr(document_ai, "extract_document", lambda *a, **kw: pytest.fail("must not call provider"))
    r = http.post(
        "/api/operator/document-check",
        headers=headers("Demo Operator"),
        files={"file": ("permit.pdf", make_pdf(1), "application/pdf")},
    )
    assert r.status_code == 503
    assert "disabled" in r.json()["detail"].lower()


def test_unsupported_language_rejected_before_provider(env, monkeypatch):
    _, http, headers, _ = env
    monkeypatch.setenv("LC_DOCUMENT_AI_ENABLED", "on")
    monkeypatch.setattr(document_ai, "extract_document", lambda *a, **kw: pytest.fail("must not call provider"))
    r = http.post(
        "/api/operator/document-check",
        headers=headers("Demo Operator"),
        data={"language": "fr-FR"},
        files={"file": ("permit.pdf", make_pdf(1), "application/pdf")},
    )
    assert r.status_code == 422


# --- Synthetic sample PDFs ---

@pytest.mark.parametrize("kind", ["matching", "mismatch"])
def test_synthetic_sample_pdfs_are_valid_and_pass_upload_validator(env, kind):
    _, http, headers, seed_permit = env
    seed_permit(feeder_id=2, section=5)
    r = http.get(f"/api/operator/document-ai/sample/{kind}", headers=headers("Demo Operator"))
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/pdf")
    assert r.headers["cache-control"] == "no-store"
    assert f"synthetic-lc-{kind}.pdf" in r.headers["content-disposition"]
    assert r.content.startswith(b"%PDF-")

    meta = document_ai.validate_upload(r.content, f"synthetic-lc-{kind}.pdf", "application/pdf")
    assert meta["format"] == "pdf"
    assert meta["estimated_pages"] == 1
    assert meta["canonical_filename"] == "permit.pdf"


# --- Upload validation ---

def test_valid_png_and_jpeg_pass_validation():
    p = document_ai.validate_upload(make_png(), "scan.png", "image/png")
    assert p["format"] == "png" and p["canonical_filename"] == "permit.png"
    j = document_ai.validate_upload(make_jpeg(), "photo.JPG", "image/jpeg")
    assert j["format"] == "jpeg" and j["canonical_filename"] == "permit.jpg"


@pytest.mark.parametrize("data,name,mime,expected_status", [
    (b"", "permit.pdf", "application/pdf", 400),
    (make_pdf(1), "permit.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", 415),
    (make_pdf(1), "permit.zip", "application/zip", 415),
    (make_pdf(1), "permit.gif", "image/gif", 415),
    (make_pdf(1), "permit.exe", "application/octet-stream", 415),
    (make_pdf(1), "permit.exe.pdf", "application/pdf", 415),
    (make_pdf(1), "permit.js.pdf", "application/pdf", 415),
    (make_png(), "disguised.pdf", "application/pdf", 415),
    (b"#!/bin/sh\necho hi", "fake.png", "image/png", 415),
    (make_pdf(1), "permit.pdf", "text/html", 415),
    (b"%PDF-9.9\n%%EOF", "badver.pdf", "application/pdf", 415),
    (b"%PDF-1.4\ntruncated", "trunc.pdf", "application/pdf", 415),
    (make_pdf(1, b"/Encrypt 9 0 R"), "locked.pdf", "application/pdf", 422),
    (make_pdf(1, b"/JavaScript (app.alert(1))"), "js.pdf", "application/pdf", 415),
    (make_pdf(1, b"/Launch << /F (cmd.exe) >>"), "launch.pdf", "application/pdf", 415),
    (make_pdf(1, b"/EmbeddedFile << >>"), "embed.pdf", "application/pdf", 415),
    (make_pdf(0), "nopages.pdf", "application/pdf", 422),
    (make_pdf(6), "sixpages.pdf", "application/pdf", 422),
    (b"\x89PNG\r\n\x1a\nshort", "short.png", "image/png", 415),
    (b"\xff\xd8\xff\xe0" + b"\x00" * 30, "noend.jpg", "image/jpeg", 415),
])
def test_upload_validation_rejects_unsafe_and_malformed_files(data, name, mime, expected_status):
    with pytest.raises(document_ai.DocumentValidationError) as exc:
        document_ai.validate_upload(data, name, mime, size_limit=5_000_000, page_limit=5)
    assert exc.value.status == expected_status


def test_upload_validation_rejects_oversized_file():
    with pytest.raises(document_ai.DocumentValidationError) as exc:
        document_ai.validate_upload(b"%PDF-1.4\n" + b"0" * 2048 + b"\n%%EOF", "big.pdf", "application/pdf", size_limit=1024)
    assert exc.value.status == 413
    assert exc.value.code == "FILE_TOO_LARGE"


# --- Normalization ---

def test_normalization_rules():
    assert document_ai.normalize_feeder("Feeder 2") == (2, "ok")
    assert document_ai.normalize_feeder("Mango (Feeder 2)") == (2, "ok")
    assert document_ai.normalize_feeder("ఫీడర్ నంబర్ ౨") == (2, "ok")
    assert document_ai.normalize_feeder("फीडर २") == (2, "ok")
    assert document_ai.normalize_feeder("Mango and Lotus") == (None, "ambiguous")
    assert document_ai.normalize_feeder("Banana Feeder") == (None, "unknown")
    assert document_ai.normalize_feeder(None) == (None, "missing")

    assert document_ai.normalize_section("Pole 5") == (5, "ok")
    assert document_ai.normalize_section("పోల్ ౫") == (5, "ok")
    assert document_ai.normalize_section("पोल ५") == (5, "ok")
    assert document_ai.normalize_section("Pole 5 or 6") == (None, "ambiguous")
    assert document_ai.normalize_section("corner pole") == (None, "unknown")
    assert document_ai.normalize_section("") == (None, "missing")

    assert document_ai.normalize_date("2026-12-27") == "2026-12-27"
    assert document_ai.normalize_date("27/12/2026") == "2026-12-27"
    assert document_ai.normalize_date("27-12-2026") == "2026-12-27"
    assert document_ai.normalize_date("32-12-2026") is None


# --- Deterministic comparison ---

def _permit(feeder_id=2, section=5, created_at="2026-12-27T08:00:00+00:00"):
    return {
        "id": 10,
        "feeder_id": feeder_id,
        "feeder_name": rules.FEEDERS[feeder_id][0],
        "section": section,
        "state": "APPROVAL",
        "created_at": created_at,
    }


def test_compare_exact_match_and_ignores_extra_fields():
    parsed = document_ai._parse_extract_results(
        make_extract_result(extra_fields={"unexpected_key": "must_be_ignored", "approve": True})
    )
    assert "unexpected_key" not in parsed["fields"]
    res = document_ai.compare_with_permit(parsed, _permit(), ["Mahesh", "Ramesh", "Suresh"])
    assert res["verdict"] == "MATCH"
    assert res["reasons"] == []
    assert "feeder" in res["matched_fields"]
    assert "section" in res["matched_fields"]


@pytest.mark.parametrize("override_fields,override_conf,expected_status,expected_field", [
    ({"feeder": "Lotus (Feeder 1)"}, None, "MISMATCH", "feeder"),
    ({"feeder": None}, None, "MISSING", "feeder"),
    ({"feeder": "Mango (Feeder 2)"}, {"feeder": 0.4}, "LOW_CONFIDENCE", "feeder"),
    ({"feeder": "Mango or Lotus"}, None, "MISMATCH", "feeder"),
    ({"section": "Pole 9"}, None, "MISMATCH", "section"),
    ({"section": None}, None, "MISSING", "section"),
    ({"section": "Pole 5"}, {"section": 0.55}, "LOW_CONFIDENCE", "section"),
])
def test_compare_blocks_on_required_field_issues(override_fields, override_conf, expected_status, expected_field):
    parsed = document_ai._parse_extract_results(make_extract_result(fields=override_fields, confidences=override_conf))
    res = document_ai.compare_with_permit(parsed, _permit(), ["Mahesh", "Ramesh", "Suresh"], threshold=0.6)
    assert res["verdict"] == "BLOCKED"
    by_field = {c["field"]: c for c in res["field_checks"]}
    assert by_field[expected_field]["status"] == expected_status


def test_compare_advisory_differences_do_not_block_when_required_match():
    parsed = document_ai._parse_extract_results(make_extract_result(fields={
        "permit_date": "2026-12-20",
        "crew_names": ["Ramesh", "Unknown Person"],
        "time_window": None,
        "work_description": None,
    }))
    res = document_ai.compare_with_permit(parsed, _permit(), ["Mahesh", "Ramesh", "Suresh"])
    assert res["verdict"] == "MATCH"
    by_field = {c["field"]: c for c in res["field_checks"]}
    assert by_field["permit_date"]["status"] == "MISMATCH"
    assert by_field["crew_names"]["status"] == "MISMATCH"
    assert by_field["time_window"]["status"] == "MISSING"
    assert by_field["work_description"]["status"] == "MISSING"


def test_compare_blocks_when_no_permit_exists():
    parsed = document_ai._parse_extract_results(make_extract_result())
    res = document_ai.compare_with_permit(parsed, None, [])
    assert res["verdict"] == "BLOCKED"
    assert any("no active" in r.lower() for r in res["reasons"])


# --- SDK lifecycle & sanitized provider errors ---

def test_extract_document_sdk_wire_contract(monkeypatch):
    monkeypatch.setenv("LC_DOCUMENT_AI_ENABLED", "on")
    fake = FakeDocAiClient(statuses=["queued", "completed"])
    out = document_ai.extract_document(
        make_pdf(1), "permit.pdf", "application/pdf",
        language="te-IN", client=fake, timeout=12.0, poll_timeout=10.0, poll_interval=0.0,
    )
    assert out["model"] == "sarvam-vision-v1"
    assert out["fields"]["feeder"] == "Mango (Feeder 2)"
    assert [c[0] for c in fake.calls] == ["extract", "status", "status", "results"]
    extract_kw = fake.calls[0][1]
    assert "model" not in extract_kw  # omitted per sarvamai 0.1.52 contract
    assert extract_kw["mode"] == "basic"
    assert extract_kw["language"] == "te-IN"
    assert extract_kw["file"][0][0] == "permit.pdf"
    assert extract_kw["request_options"] == {"timeout_in_seconds": 12.0, "max_retries": 0}


def test_extract_document_handles_rejected_quota_timeout_and_bad_shape(monkeypatch):
    monkeypatch.setenv("LC_DOCUMENT_AI_ENABLED", "on")

    class PaymentRequiredError(Exception):
        status_code = 402

    with pytest.raises(document_ai.DocumentAIUnavailable) as exc1:
        document_ai.extract_document(
            make_pdf(1), "permit.pdf", "application/pdf",
            client=FakeDocAiClient(statuses=["rejected"]), poll_interval=0.0,
        )
    assert exc1.value.code == "JOB_REJECTED" and exc1.value.status == 502

    with pytest.raises(document_ai.DocumentAIUnavailable) as exc2:
        document_ai.extract_document(
            make_pdf(1), "permit.pdf", "application/pdf",
            client=FakeDocAiClient(start_error=PaymentRequiredError("sk_secret_should_not_leak")),
        )
    assert exc2.value.code == "QUOTA_EXHAUSTED" and exc2.value.status == 503
    assert "sk_secret" not in str(exc2.value)

    with pytest.raises(document_ai.DocumentAIUnavailable) as exc3:
        document_ai.extract_document(
            make_pdf(1), "permit.pdf", "application/pdf",
            client=FakeDocAiClient(results={"type": "parse", "result": {}}, statuses=["completed"]),
            poll_interval=0.0,
        )
    assert exc3.value.code == "INVALID_RESPONSE"

    with pytest.raises(document_ai.DocumentAIUnavailable) as exc4:
        document_ai.extract_document(
            make_pdf(1), "permit.pdf", "application/pdf",
            client=FakeDocAiClient(start_error=TimeoutError("timed out")),
        )
    assert exc4.value.code == "TIMEOUT" and exc4.value.status == 504


# --- End-to-end API behavior, state invariance, audit sanitization, and rate limiting ---

def test_endpoint_verdict_audit_without_content_and_state_invariance(env, monkeypatch):
    store, http, headers, seed_permit = env
    pid = seed_permit(feeder_id=2, section=5, target_state="APPROVAL")
    monkeypatch.setenv("LC_DOCUMENT_AI_ENABLED", "on")

    secret_work = "SENSITIVE_PRIVATE_NOTE_XYZ_987"
    fake_out = document_ai._parse_extract_results(make_extract_result(fields={
        "feeder": "Lotus (Feeder 1)",
        "section": "Pole 9",
        "work_description": secret_work,
    }))
    monkeypatch.setattr(document_ai, "extract_document", lambda *a, **kw: fake_out)

    r = http.post(
        "/api/operator/document-check",
        headers=headers("Demo Operator"),
        data={"language": "en-IN"},
        files={"file": ("private-john-doe-form.pdf", make_pdf(1), "application/pdf")},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["verdict"] == "BLOCKED"
    assert body["advisory_only"] is True
    assert body["electrical_safety_assessment"] is False
    assert body["content_stored"] is False
    assert body["permit_ref"]["id"] == pid
    assert body["permit_ref"]["state"] == "APPROVAL"

    # Permit state must remain unchanged.
    assert store.status()["state"] == "APPROVAL"

    # Audit event contains only metadata + field names, never filename or extracted text.
    with sqlite3.connect(store.path) as db:
        row = db.execute("SELECT action, detail FROM events ORDER BY id DESC LIMIT 1").fetchone()
    assert row[0] == "document_ai_check_completed"
    assert "verdict=BLOCKED" in row[1]
    assert "mismatched=feeder,section" in row[1]
    assert "content=not_stored" in row[1]
    assert "private-john-doe" not in row[1]
    assert secret_work not in row[1]
    assert "Lotus" not in row[1]

    # Audit endpoint exposes the sanitized detail projection.
    audit_res = http.get("/api/operator/audit?action=document_ai_check_completed", headers=headers("Demo Operator"))
    assert audit_res.status_code == 200
    assert audit_res.json()["items"][0]["detail"] == row[1]


def test_endpoint_rate_limit_enforced(env, monkeypatch):
    _, http, headers, _ = env
    monkeypatch.setenv("LC_DOCUMENT_AI_ENABLED", "on")
    monkeypatch.setenv("RATE_DOCUMENT_PER_MIN", "2")
    monkeypatch.setattr(
        document_ai, "extract_document",
        lambda *a, **kw: document_ai._parse_extract_results(make_extract_result()),
    )
    op = headers("Demo Operator")
    for _ in range(2):
        r = http.post(
            "/api/operator/document-check",
            headers=op,
            files={"file": ("permit.pdf", make_pdf(1), "application/pdf")},
        )
        assert r.status_code == 200
    r3 = http.post(
        "/api/operator/document-check",
        headers=op,
        files={"file": ("permit.pdf", make_pdf(1), "application/pdf")},
    )
    assert r3.status_code == 429


def test_document_ai_ui_present_and_follows_security_rules():
    html = Path("static/operator.html").read_text(encoding="utf-8")
    assert 'data-panel="document-ai-panel"' in html
    assert 'id="document-ai-panel"' in html
    assert "Document AI cross-check (advisory)" in html
    assert "Advisory cross-check only." in html
    assert "SYNTHETIC DEMO" in html.upper()
    assert "document.createElement" in html
    assert "sessionStorage.setItem(" not in html
