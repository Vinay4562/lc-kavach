import json
from types import SimpleNamespace as NS

import httpx
import pytest
from sarvamai import SarvamAI

import check_sarvam
import extraction
from conftest import FAKE_EXTRACTION, GOOD, reply
from rules import handle

TEXT = "Feeder number 2 pole 5 ki LC kavali"


def test_reasoning_configuration():
    seen = {}

    def call(**kwargs):
        seen.update(kwargs)
        return reply(json.dumps(GOOD))

    extraction.extract(NS(chat=NS(completions_v2=call)), TEXT)
    assert seen["reasoning_effort"] is None and seen["model"] == "sarvam-105b"
    assert seen["response_format"]["json_schema"]["strict"] is True
    assert seen["request_options"] == {"timeout_in_seconds": 8, "max_retries": 0}


def test_wire_request_sends_null_reasoning_to_v2():
    """Real SDK with a fake network: checks what would actually be sent."""
    sent = []

    def server(request):
        sent.append(request)
        return httpx.Response(500, json={})

    client = SarvamAI(api_subscription_key="x",
                      httpx_client=httpx.Client(transport=httpx.MockTransport(server)))
    with pytest.raises(extraction.ExtractionError):
        extraction.extract(client, TEXT)
    body = json.loads(sent[0].content)
    assert len(sent) == 1 and sent[0].url.path == "/v2/chat/completions"
    assert "reasoning_effort" in body and body["reasoning_effort"] is None


def test_conflicting_values_are_blocked():
    text = "Feeder number 2 Temple feeder pole 5 ki LC kavali"
    assert extraction.check(extraction.Extraction(**GOOD), text) == "disagrees_with_rules"


def test_live_script_reports_failures_and_hides_key(capsys):
    def call(**kwargs):
        raise RuntimeError("bad key SECRET123")

    assert check_sarvam.run(NS(chat=NS(completions_v2=call)), "SECRET123") == 6
    out = capsys.readouterr().out
    assert "0 of 6" in out and "SECRET123" not in out


def test_rules_block_return_even_if_model_calls_it_a_request(capsys):
    """The live failure of December 25: the model said request_lc for an LC return."""
    assert check_sarvam.run(NS(chat=FAKE_EXTRACTION), "k") == 0
    assert "model check: agrees | request: blocked" in capsys.readouterr().out


@pytest.mark.parametrize("text", ["Feeder number 2 pole 5 LC return chestunnam",
                                  "Feeder 2 pole 5 LC రిటర్న్", "Feeder 2 pole 5 LC వాపస్"])
def test_return_wording_never_opens_or_confirms_a_request(text):
    session = {}
    handle(session, text)
    assert session == {}
    handle(session, TEXT)
    handle(session, text)
    assert session.get("state") != "APPROVAL"


def test_line_clear_wording_is_still_a_request():
    session = {}
    handle(session, "Feeder 2 pole 5 ki line clear kavali")
    assert session["state"] == "READBACK"
