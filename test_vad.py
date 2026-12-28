"""Unit, mocked MediaRecorder, route, and UI tests for adaptive client-side VAD mic auto-stop."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app as web

ROOT = Path(__file__).parent
INDEX_HTML = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
VAD_JS = ROOT / "static" / "vad.js"


def _run_node(script: str) -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node binary not available in test environment")
    proc = subprocess.run(
        [node, "-e", script],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout.strip())


def test_vad_js_route_served_with_no_cache():
    client = TestClient(web.app)
    res = client.get("/vad.js")
    assert res.status_code == 200
    assert "createVadTracker" in res.text
    assert res.headers.get("cache-control") == "no-cache"


def test_vad_silence_triggers_no_speech_at_5s():
    data = _run_node(
        """
        const vad = require('./static/vad.js');
        const tr = vad.createVadTracker({ startedAt: 0 });
        let result = null, at = null;
        for (let t = 0; t <= 6000; t += 60) {
          const act = tr.update({ rms: 0.004 }, t);
          if (act) { result = act; at = t; break; }
        }
        console.log(JSON.stringify({ result, at, status: tr.status() }));
        """
    )
    assert data["result"] == "no_speech"
    assert 5000 <= data["at"] <= 5100
    assert data["status"]["speechDetected"] is False


def test_vad_speech_then_1_5s_silence_auto_stops():
    data = _run_node(
        """
        const vad = require('./static/vad.js');
        const tr = vad.createVadTracker({ startedAt: 0 });
        let result = null, at = null;
        for (let t = 0; t <= 5000; t += 60) {
          const rms = (t >= 420 && t <= 1620) ? 0.14 : 0.005;
          const act = tr.update({ rms }, t);
          if (act) { result = act; at = t; break; }
        }
        console.log(JSON.stringify({ result, at, status: tr.status() }));
        """
    )
    assert data["result"] == "auto_stop"
    assert data["status"]["speechDetected"] is True
    # Last speech frame at 1620ms -> auto-stop at 1620 + 1500 = 3120ms (+<=60ms frame step).
    assert 3120 <= data["at"] <= 3180


def test_vad_mid_sentence_pause_under_1_5s_does_not_cut():
    data = _run_node(
        """
        const vad = require('./static/vad.js');
        const tr = vad.createVadTracker({ startedAt: 0 });
        let result = null, at = null;
        for (let t = 0; t <= 7000; t += 60) {
          // Speech 420..1200, pause 1260..2400 (1.2s < 1.5s), speech 2460..3400, then silence.
          const speaking = (t >= 420 && t <= 1200) || (t >= 2460 && t <= 3400);
          const act = tr.update({ rms: speaking ? 0.15 : 0.004 }, t);
          if (act) { result = act; at = t; break; }
        }
        console.log(JSON.stringify({ result, at }));
        """
    )
    assert data["result"] == "auto_stop"
    # Must NOT have cut during the 1.2s mid-sentence pause; stops after second clause (~4900ms).
    assert 4860 <= data["at"] <= 5000


def test_vad_min_duration_guard_holds_short_speech():
    data = _run_node(
        """
        const vad = require('./static/vad.js');
        const tr = vad.createVadTracker({ startedAt: 0, minDurationMs: 2000, silenceMs: 500 });
        let result = null, at = null;
        for (let t = 0; t <= 4000; t += 60) {
          const rms = (t >= 400 && t <= 600) ? 0.15 : 0.004;
          const act = tr.update({ rms }, t);
          if (act) { result = act; at = t; break; }
        }
        console.log(JSON.stringify({ result, at }));
        """
    )
    assert data["result"] == "auto_stop"
    assert data["at"] >= 2000


def test_vad_adaptive_noise_floor_handles_substation_hum():
    data = _run_node(
        """
        const vad = require('./static/vad.js');
        // Steady loud 50Hz substation transformer hum (~0.07 RMS) with no speech.
        const trHum = vad.createVadTracker({ startedAt: 0 });
        let humResult = null, humAt = null;
        for (let t = 0; t <= 6500; t += 60) {
          const rms = 0.068 + ((t % 120 === 0) ? 0.005 : -0.003);
          const act = trHum.update({ rms }, t);
          if (act) { humResult = act; humAt = t; break; }
        }
        // Same substation hum WITH clear speech above hum (~0.24 RMS).
        const trSp = vad.createVadTracker({ startedAt: 0 });
        let spResult = null, spAt = null;
        for (let t = 0; t <= 6500; t += 60) {
          const rms = (t >= 600 && t <= 1800) ? 0.24 : 0.07;
          const act = trSp.update({ rms }, t);
          if (act) { spResult = act; spAt = t; break; }
        }
        console.log(JSON.stringify({
          humResult, humAt, humThreshold: trHum.status().threshold,
          spResult, spAt,
        }));
        """
    )
    assert data["humResult"] == "no_speech"
    assert data["humThreshold"] > 0.12
    assert data["spResult"] == "auto_stop"
    assert 3300 <= data["spAt"] <= 3420


def test_vad_single_click_spike_does_not_trigger_speech():
    data = _run_node(
        """
        const vad = require('./static/vad.js');
        const tr = vad.createVadTracker({ startedAt: 0 });
        let result = null;
        for (let t = 0; t <= 5500; t += 60) {
          const rms = (t === 600) ? 0.30 : 0.004;
          const act = tr.update({ rms }, t);
          if (act) { result = act; break; }
        }
        console.log(JSON.stringify({ result, speechDetected: tr.status().speechDetected }));
        """
    )
    assert data["result"] == "no_speech"
    assert data["speechDetected"] is False


def test_vad_max_duration_15s_auto_sends():
    data = _run_node(
        """
        const vad = require('./static/vad.js');
        const tr = vad.createVadTracker({ startedAt: 0 });
        let result = null, at = null;
        for (let t = 0; t <= 16000; t += 60) {
          // Calibrate quiet background, then speak continuously until 15s hard cap.
          const rms = t < 240 ? 0.005 : 0.18;
          const act = tr.update({ rms }, t);
          if (act) { result = act; at = t; break; }
        }
        console.log(JSON.stringify({ result, at }));
        """
    )
    assert data["result"] == "max_duration"
    assert 15000 <= data["at"] <= 15060


def test_vad_mocked_mediarecorder_auto_stop_cancel_no_speech_and_manual():
    data = _run_node(
        """
        const vad = require('./static/vad.js');
        function runFlow(mode) {
          let stopped = false, sent = false, discarded = false, stopReason = 'manual';
          const tracks = [{ stopped: false, stop() { this.stopped = true; } }];
          const chunks = [];
          const rec = {
            state: 'recording',
            ondataavailable: null,
            onstop: null,
            stop() {
              if (this.state !== 'recording') return;
              this.state = 'inactive';
              stopped = true;
              tracks.forEach(t => t.stop());
              if (this.onstop) this.onstop();
            },
          };
          const tr = vad.createVadTracker({ startedAt: 0 });
          rec.onstop = () => {
            if (discarded || stopReason === 'cancel' || stopReason === 'no_speech') {
              chunks.length = 0;
              return;
            }
            sent = true;
          };
          chunks.push(new Uint8Array([1, 2, 3]));
          for (let t = 0; t <= 16000; t += 60) {
            if (mode === 'manual' && t === 1200) {
              stopReason = 'manual'; tr.stop('manual'); rec.stop(); break;
            }
            if (mode === 'cancel' && t === 1200) {
              discarded = true; stopReason = 'cancel'; tr.stop('cancel'); rec.stop(); break;
            }
            const rms =
              mode === 'no_speech' ? 0.003 :
              mode === 'auto_stop' ? ((t >= 420 && t <= 1320) ? 0.16 : 0.004) :
              (t < 240 ? 0.004 : 0.16);
            const act = tr.update({ rms }, t);
            if (act === 'no_speech') {
              discarded = true; stopReason = 'no_speech'; rec.stop(); break;
            } else if (act === 'auto_stop' || act === 'max_duration') {
              stopReason = act; rec.stop(); break;
            }
          }
          return { stopped, sent, discarded, stopReason, trackStopped: tracks[0].stopped, chunksLen: chunks.length };
        }
        console.log(JSON.stringify({
          auto_stop: runFlow('auto_stop'),
          no_speech: runFlow('no_speech'),
          cancel: runFlow('cancel'),
          manual: runFlow('manual'),
          max_duration: runFlow('max_duration'),
        }));
        """
    )
    assert data["auto_stop"] == {"stopped": True, "sent": True, "discarded": False, "stopReason": "auto_stop", "trackStopped": True, "chunksLen": 1}
    assert data["no_speech"] == {"stopped": True, "sent": False, "discarded": True, "stopReason": "no_speech", "trackStopped": True, "chunksLen": 0}
    assert data["cancel"] == {"stopped": True, "sent": False, "discarded": True, "stopReason": "cancel", "trackStopped": True, "chunksLen": 0}
    assert data["manual"] == {"stopped": True, "sent": True, "discarded": False, "stopReason": "manual", "trackStopped": True, "chunksLen": 1}
    assert data["max_duration"] == {"stopped": True, "sent": True, "discarded": False, "stopReason": "max_duration", "trackStopped": True, "chunksLen": 1}


def test_index_html_vad_ui_and_guardrails_contract():
    for needle in (
        '<script src="/vad.js"></script>',
        'id="cancel-rec-btn"',
        'id="skip-audio-btn"',
        "Auto-stops when you finish speaking",
        "Listening… speak now.",
        "No speech heard — tap the mic and speak clearly when ready. No permit change.",
        "कोई आवाज़ नहीं सुनी गई",
        "మాట వినిపించలేదు",
        "MAX_REC_MS",
        "stopVadLoop()",
        "window.LCVad.createVadTracker",
        "Uploading and processing",
        "Recording cancelled — nothing sent.",
        "Tap again when done (max 15s)",
    ):
        assert needle in INDEX_HTML, needle
    assert VAD_JS.exists()
    # Ensure no backend state changes introduced inside vad.js.
    vad_text = VAD_JS.read_text(encoding="utf-8")
    for forbidden in ("fetch(", "/voice", "/decide", "/clear", "localStorage"):
        assert forbidden not in vad_text
