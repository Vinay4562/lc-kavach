from rules import decide, handle

def run(*lines):
    s = {}
    for line in lines:
        handle(s, line)
    return s.get("state")

ASK = "feeder number two pole 5 ki LC kavali"

def test_correct_readback():
    assert run(ASK, "feeder 2, pole five") == "APPROVAL"

def test_wrong_feeder_blocked():
    assert run(ASK, "feeder 3 pole 5") is None

def test_wrong_pole_blocked():
    assert run(ASK, "feeder 2 pole 4") is None

def test_negation_blocked():
    assert run(ASK, "feeder 2 pole 5 కాదు") is None

def test_two_feeders_rejected():
    assert run("feeder 2 లేదా feeder 3 pole 5") is None

def test_missing_pole_rejected():
    assert run("mango feeder LC kavali") is None

def test_approve_then_voice_cancel_cannot_clear():
    s = {}
    handle(s, ASK); handle(s, "feeder 2 pole 5")
    assert decide(s, True)
    handle(s, "cancel")
    assert s["state"] == "ACTIVE"

def test_cannot_approve_unverified():
    s = {}
    handle(s, ASK)
    assert not decide(s, True)

def test_heard_from_live_run():
    assert run("Feeder number 2 pole 5-కి LC కావాలి.", "Feeder, Feeder 2 and Pole 5-కి LC కావాలి.") == "APPROVAL"

def active():
    s = {}
    handle(s, ASK); handle(s, "feeder 2 pole 5"); decide(s, True)
    handle(s, "LC return")
    return s

def test_early_return_blocked():
    s = active()
    for line in ["Ramesh clear", "Suresh clear", "Suresh clear", "Mahesh not clear", "cancel"]:
        handle(s, line)
    assert s["state"] == "RETURNING"

def test_all_clear_returns():
    s = active()
    for name in ["Ramesh", "Suresh", "Mahesh"]:
        handle(s, f"{name} clear")
    assert s["state"] == "RETURNED"

def test_question_is_not_confirmation():
    s = active()
    for line in ["Ramesh clear", "Suresh clear", "Mahesh, clear?"]:
        handle(s, line)
    assert s["state"] == "RETURNING"
