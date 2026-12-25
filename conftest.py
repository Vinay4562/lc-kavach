import io
import json
import os
import tempfile
import wave
from types import SimpleNamespace as NS

import pytest

os.environ.setdefault("LC_DB", os.path.join(tempfile.mkdtemp(), "import.db"))


def make_wav(seconds=0.5):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\0\0" * int(16000 * seconds))
    return out.getvalue()


WAV = make_wav()
GOOD = {"intent": "request_lc", "feeder_identifier": "2", "section_identifier": "5",
        "work_description": None, "crew_names": [], "missing_fields": [], "ambiguous_fields": []}


def reply(content, finish="stop"):
    return NS(choices=[NS(finish_reason=finish, message=NS(content=content))])


FAKE_EXTRACTION = NS(completions_v2=lambda **k: reply(json.dumps(GOOD)))


@pytest.fixture(autouse=True)
def fresh_rate_limit():
    import app
    app.limiter.hits.clear()
