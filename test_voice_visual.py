from pathlib import Path


HTML = (Path(__file__).parent / "static" / "index.html").read_text(encoding="utf-8")


def test_voice_ui_has_accessible_waveform_and_stage_feedback():
    assert 'id="audio-visual"' in HTML
    assert 'id="waveform"' in HTML
    assert 'aria-live="polite"' in HTML
    assert "startElapsed()" in HTML
    assert "Uploading and processing" in HTML


def test_microphone_visualizer_uses_live_stream_and_respects_reduced_motion():
    assert "createMediaStreamSource(stream)" in HTML
    assert "prefers-reduced-motion: reduce" in HTML
    assert "if(!reducedMotion)visualFrame=requestAnimationFrame(draw)" in HTML


def test_voice_visual_resources_are_cleaned_up_on_session_expiry_and_recording_stop():
    assert "registerSessionCleanup(()=>" in HTML
    assert "stopVisual();$('b').disabled=true" in HTML
    assert "stopVisual();$('b').className=''" in HTML


def test_tts_playback_disables_microphone_until_audio_finishes():
    assert "ttsPlaying=true;$('b').disabled=true" in HTML
    assert "if(ttsPlaying)return" in HTML
    # Updated for Checkpoint 4 Skip audio button: playback still waits on onended/onerror
    # and may also be resolved early only by the user's playback-only Skip audio button.
    assert "audio.onended=()=>{resolveReplyAudio=null;resolve()}" in HTML
    assert "audio.onerror=()=>{resolveReplyAudio=null;resolve()}" in HTML
    assert "resolveReplyAudio=()=>{skipped=true;resolve()}" in HTML
