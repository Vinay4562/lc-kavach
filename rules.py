"""Deterministic LC checks for Telugu, English and Hindi. No LLM decides state."""
import re

import personality

FEEDERS = {
    1: ["lotus", "లోటస్", "लोटस"],
    2: ["mango", "మామిడి", "మ్యాంగో", "मैंगो"],
    3: ["temple", "టెంపుల్", "గుడి", "टेम्पल", "मंदिर"],
}
NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "ఒకటి": 1, "రెండు": 2, "మూడు": 3, "నాలుగు": 4, "ఐదు": 5,
    "వన్": 1, "టూ": 2, "త్రీ": 3, "ఫోర్": 4, "ఫైవ్": 5,
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5,
    "छह": 6, "छः": 6, "सात": 7, "आठ": 8, "नौ": 9, "दस": 10,
}
NEGATIONS = {
    "not", "no", "never", "cannot", "can't", "dont", "don't", "isnt", "isn't", "ain't",
    "కాదు", "వద్దు", "వద్దూ", "లేదు", "కాలేదు", "అవ్వలేదు", "లేను",
    "చేయొద్దు", "చేయవద్దు", "చేయకండి", "ఇవ్వద్దు", "ఇవ్వకండి", "ఇవ్వదు", "కావొద్దు",
    "vaddu", "vaddhu", "kadu", "kaadu", "ledu", "kaaledu", "kaledu", "avvaledu", "avvadu",
    "cheyoddu", "ivvadu", "cheyakandi", "ivvakandi",
    "नहीं", "नही", "मत", "ना", "nahi", "nahin", "nhi", "mat",
}
QUESTION_WORDS = {
    "kya", "क्या", "kab", "कब", "kaun", "कौन", "kahan", "कहाँ", "कहां",
    "kaise", "कैसे", "kyun", "क्यों", "क्यो",
    "ayyada", "ayinda", "ayyinda", "kavala", "eppudu", "ekkada", "evaru", "enduku", "ela",
    "కావాలా", "అయిందా", "అయ్యిందా", "అయ్యాడా", "ఏంటి",
    "ఏమిటి", "ఎప్పుడు", "ఎక్కడ", "ఎవరు", "ఎందుకు", "ఎలా",
}
CREW = {
    "Ramesh": ["ramesh", "రమేష్", "रमेश"],
    "Suresh": ["suresh", "సురేష్", "सुरेश"],
    "Mahesh": ["mahesh", "మహేష్", "महेश"],
}
RETURN = {"return", "రిటర్న్", "రెటర్న్", "రెట్న్", "रिटर्न", "వాపస్", "వాపసు", "वापस", "लौटाना", "लौटाएं", "vapas", "wapas"}
RETURN_PHRASES = (
    {"తిరిగి", "ఇస్తున్నాను"},
    {"తిరిగి", "ఇచ్చేస్తున్నా"},
    {"close", "cheyandi"},
    {"close", "చేయండి"},
    {"క్లోజ్", "చేయండి"},
    {"క్లోజ్", "cheyandi"},
    {"వాపస్", "ఇస్తున్నాను"},
    {"వాపసు", "ఇస్తున్నాను"},
    {"వాపస్", "ఇచ్చేస్తున్నా"},
    {"వాపసు", "ఇచ్చేస్తున్నా"},
    {"వాపస్", "చేయండి"},
    {"వాపసు", "చేయండి"},
    {"రిటర్న్", "చేయండి"},
    {"return", "చేయండి"},
    {"क्लोज", "करो"},
    {"क्लोज", "करें"},
    {"बंद", "करो"},
    {"बंद", "करें"},
)
CLEAR = {"clear", "క్లియర్", "क्लियर", "साफ"}
GIVING_BACK = RETURN | {"returned", "returning", "surrender", "वापसी"}
CANCEL = {"cancel", "రద్దు", "క్యాన్సిల్", "रद्द"}

# Positive-only allowlist for crew confirmations: only the crew member's name,
# a clear word, and these plain first-person/status words are accepted.
# "is" is intentionally excluded so "is Ramesh clear" (missing '?') fails closed.
CONFIRM_WORDS = {
    "i", "am", "now", "nenu", "నేను", "అయ్యాను", "అయింది", "అయ్యింది", "ayyanu", "ayyindi",
    "मैं", "हूं", "हूँ", "है", "हो", "गया", "गई",
}

HI = {
    "question": personality.sorry_reply("question", "hi-IN", 0),
    "active": personality.sorry_reply("active", "hi-IN", 0),
    "return_started": "LC वापसी रोककर रखी गई है। हर कर्मचारी अपना नाम बोलकर क्लियर की पुष्टि करे।",
    "crew_unclear": personality.sorry_reply("crew_unclear", "hi-IN", 0),
    "crew_negation": personality.sorry_reply("crew_negation", "hi-IN", 0),
    "crew_duplicate": personality.sorry_reply("crew_duplicate", "hi-IN", 0, left="{left}"),
    "crew_left": "{name} की पुष्टि दर्ज हुई। अभी बाकी: {left}। LC वापस नहीं हुई है।",
    "all_clear": personality.returned_well_done("hi-IN"),
    "cancel": "अनुरोध रद्द किया गया। नया अनुरोध स्पष्ट रूप से बताएं।",
    "approval": personality.sorry_reply("approval", "hi-IN", 0),
    "readback_ok": personality.readback_encouraging("hi-IN"),
    "mismatch": personality.sorry_reply("mismatch", "hi-IN", 0),
    "missing": personality.sorry_reply("missing", "hi-IN", 0),
    "negation": personality.sorry_reply("negation", "hi-IN", 0),
    "not_request": personality.sorry_reply("not_request", "hi-IN", 0),
    "return_wrong_state": personality.sorry_reply("return_wrong_state", "hi-IN", 0),
    "ambiguous": personality.sorry_reply("ambiguous", "hi-IN", 0),
    "silence": personality.sorry_reply("silence", "hi-IN", 0),
    "readback": "फीडर {feeder}, पोल {section}। कृपया फीडर और पोल नंबर दोबारा बोलें।",
    "blocked": personality.sorry_reply("blocked", "hi-IN", 0),
}
TE = {
    "question": personality.sorry_reply("question", "te-IN", 0),
    "active": personality.sorry_reply("active", "te-IN", 0),
    "return_started": "రిటర్న్ ఆపి ఉంచాను. ప్రతి సిబ్బంది పేరు చెప్పి clear అనండి.",
    "crew_unclear": personality.sorry_reply("crew_unclear", "te-IN", 0),
    "crew_negation": personality.sorry_reply("crew_negation", "te-IN", 0),
    "crew_duplicate": personality.sorry_reply("crew_duplicate", "te-IN", 0, left="{left}"),
    "crew_left": "{name} క్లియర్. ఇంకా మిగిలారు: {left}. LC రిటర్న్ కాలేదు.",
    "all_clear": personality.returned_well_done("te-IN"),
    "cancel": "రద్దు చేశాను. కొత్తగా చెప్పండి.",
    "approval": personality.sorry_reply("approval", "te-IN", 0),
    "readback_ok": personality.readback_encouraging("te-IN"),
    "mismatch": personality.sorry_reply("mismatch", "te-IN", 0),
    "missing": personality.sorry_reply("missing", "te-IN", 0),
    "negation": personality.sorry_reply("negation", "te-IN", 0),
    "not_request": personality.sorry_reply("not_request", "te-IN", 0),
    "return_wrong_state": personality.sorry_reply("return_wrong_state", "te-IN", 0),
    "ambiguous": personality.sorry_reply("ambiguous", "te-IN", 0),
    "silence": personality.sorry_reply("silence", "te-IN", 0),
    "readback": "ఫీడర్ {feeder}, పోల్ {section}. ఫీడర్ మరియు పోల్ నంబర్ మళ్ళీ చెప్పండి.",
    "blocked": personality.sorry_reply("blocked", "te-IN", 0),
}
EN = {
    "question": personality.sorry_reply("question", "en-IN", 0),
    "active": personality.sorry_reply("active", "en-IN", 0),
    "return_started": "LC return requested. Every crew member must say their own name followed by clear.",
    "crew_unclear": personality.sorry_reply("crew_unclear", "en-IN", 0),
    "crew_negation": personality.sorry_reply("crew_negation", "en-IN", 0),
    "crew_duplicate": personality.sorry_reply("crew_duplicate", "en-IN", 0, left="{left}"),
    "crew_left": "{name} confirmed clear. Still pending: {left}. LC is not returned yet.",
    "all_clear": personality.returned_well_done("en-IN"),
    "cancel": "Request cancelled. Please state a new request clearly.",
    "approval": personality.sorry_reply("approval", "en-IN", 0),
    "readback_ok": personality.readback_encouraging("en-IN"),
    "mismatch": personality.sorry_reply("mismatch", "en-IN", 0),
    "missing": personality.sorry_reply("missing", "en-IN", 0),
    "negation": personality.sorry_reply("negation", "en-IN", 0),
    "not_request": personality.sorry_reply("not_request", "en-IN", 0),
    "return_wrong_state": personality.sorry_reply("return_wrong_state", "en-IN", 0),
    "ambiguous": personality.sorry_reply("ambiguous", "en-IN", 0),
    "silence": personality.sorry_reply("silence", "en-IN", 0),
    "readback": "Feeder {feeder}, Pole {section}. Please repeat the feeder and pole number.",
    "blocked": personality.sorry_reply("blocked", "en-IN", 0),
}

LC_KEYWORDS = {
    "lc", "ఎల్సి", "ఎల్సీ", "एलसी", "permit", "పర్మిట్", "परमिट",
    "feeder", "ఫీడర్", "ఫిడర్", "फीडर", "फिडर",
    "pole", "section", "పోల్", "సెక్షన్", "पोल", "सेक्शन",
}


def _catalog(language_code):
    if language_code == "hi-IN":
        return HI
    if language_code == "en-IN":
        return EN
    return TE


def has_lc_signal(token_set, heard="", crew_names=None):
    """Return True if the utterance contains any LC, feeder, pole, crew, clear, return, or negation cue."""
    if token_set & (LC_KEYWORDS | NEGATIONS | CANCEL | CLEAR):
        return True
    if is_giving_back(token_set) or is_return_phrase(token_set):
        return True
    if ("line" in token_set and "clear" in token_set) or any(a in token_set for aliases in FEEDERS.values() for a in aliases):
        return True
    roster = {n: (CREW[n] if n in CREW else [n.lower()]) for n in (crew_names if crew_names is not None else CREW)}
    if any(a in token_set for aliases in roster.values() for a in aliases):
        return True
    feeder, section = parse(heard or "")
    return feeder is not None or section is not None


def classify_personality(heard, crew_names=None):
    """Return a non-LC personality intent ONLY when no LC signal is present."""
    token_list = words(heard or "")
    if not token_list:
        return None
    if has_lc_signal(set(token_list), heard, crew_names):
        return None
    return personality.classify_non_lc(token_list, heard)


def words(text):
    digit_map = str.maketrans("०१२३४५६७८९", "0123456789")
    normalized = text.lower().translate(digit_map)
    return [str(NUMBERS.get(w, w)) for w in re.split(r"[\s,.?!:;\-–—…।॥]+", normalized) if w]


def is_return_phrase(token_set):
    return bool(token_set & RETURN) or any(phrase <= token_set for phrase in RETURN_PHRASES)


def is_giving_back(token_set):
    return bool(token_set & GIVING_BACK) or any(phrase <= token_set for phrase in RETURN_PHRASES)


def parse(text):
    w = words(text)
    feeders = {i for i, names in FEEDERS.items() if any(n in w for n in names)}

    # Token-based label parsing handles spoken numbers and Hindi Unicode
    # variants without relying on exact whitespace-sensitive regex patterns.
    feeder_labels = {"feeder", "ఫీడర్", "ఫిడర్", "फीडर", "फिडर"}
    section_labels = {"pole", "section", "పోల్", "సెక్షన్", "पोल", "सेक्शन"}

    def is_feeder_label(token):
        return token in feeder_labels or token.startswith(("फी", "फि"))

    def is_section_label(token):
        return token in section_labels or token.startswith("पो")

    def values_after(label_check):
        found = set()
        for index, token in enumerate(w):
            if not label_check(token):
                continue
            cursor = index + 1
            if cursor < len(w) and w[cursor] in {"number", "నంబర్", "नंबर"}:
                cursor += 1
            if cursor < len(w):
                try:
                    found.add(int(w[cursor]))
                except ValueError:
                    pass
        return found

    feeders |= values_after(is_feeder_label)
    sections = values_after(is_section_label)
    feeder = feeders.pop() if len(feeders) == 1 else None
    section = sections.pop() if len(sections) == 1 else None
    return (feeder if feeder in FEEDERS else None), section

_DEFAULT_TRACKER = personality.PersonalityTracker()


def handle(session, heard, crew_names=None, language_code="te-IN", tracker=None, user_key="default"):
    catalog = _catalog(language_code)
    token_list = words(heard)
    w = set(token_list)
    active_tracker = tracker if tracker is not None else _DEFAULT_TRACKER

    def say(key, **values):
        return catalog[key].format(**values)

    def sorry(key, **values):
        return personality.sorry_reply(key, language_code, active_tracker.next_sorry_opener(user_key), **values)

    state = session.get("state")
    roster = {n: (CREW[n] if n in CREW else [n.lower()]) for n in (crew_names if crew_names is not None else CREW)}

    # Non-LC personality intents only run when NO strict LC/negation/return/clear/crew cue exists.
    # They never modify permit state or crew confirmations.
    p_kind = classify_personality(heard, crew_names)
    if p_kind is not None:
        if p_kind == "electrical_redirect" and state == "READBACK" and ("?" in heard or "？" in heard or (w & QUESTION_WORDS)):
            session.clear()
        elif p_kind == "off_topic_refusal" and state == "READBACK" and ("?" in heard or "？" in heard):
            session.clear()
        cleared_list = session.get("cleared", [])
        return active_tracker.format_reply(
            user_key,
            p_kind,
            language_code=language_code,
            state=state or "IDLE",
            cleared_count=len(cleared_list),
            total_count=len(roster),
        )

    if "?" in heard or "？" in heard or (w & QUESTION_WORDS):
        # Cancel an incomplete request/read-back, but preserve RETURNING so a
        # question cannot erase the permit workflow or crew confirmation state.
        if session.get("state") == "READBACK":
            session.clear()
        return sorry("question")
    if state == "ACTIVE":
        if is_return_phrase(w) and not w & (NEGATIONS | CANCEL):
            session.update(state="RETURNING", cleared=[])
            return say("return_started")
        return sorry("active")
    if state == "RETURNING":
        named = [n for n, aliases in roster.items() if any(x in w for x in aliases)]
        if w & (NEGATIONS | CANCEL):
            return sorry("crew_negation")
        allowed = CLEAR | CONFIRM_WORDS | {a for aliases in roster.values() for a in aliases}
        if len(named) != 1 or not w & CLEAR or w - allowed:
            return sorry("crew_unclear")
        left_before = [n for n in roster if n not in session["cleared"]]
        if named[0] in session["cleared"]:
            display_left = ", ".join({"Ramesh": "रमेश", "Suresh": "सुरेश", "Mahesh": "महेश"}.get(n, n) for n in left_before) if language_code == "hi-IN" else ", ".join(left_before)
            return sorry("crew_duplicate", left=display_left)
        session["cleared"].append(named[0])
        left = [n for n in roster if n not in session["cleared"]]
        if left:
            display_name = {"Ramesh": "रमेश", "Suresh": "सुरेश", "Mahesh": "महेश"}.get(named[0], named[0]) if language_code == "hi-IN" else named[0]
            display_left = ", ".join({"Ramesh": "रमेश", "Suresh": "सुरेश", "Mahesh": "महेश"}.get(n, n) for n in left) if language_code == "hi-IN" else ", ".join(left)
            return say("crew_left", name=display_name, left=display_left)
        session["state"] = "RETURNED"
        return say("all_clear")
    if state == "RETURNED":
        session.clear()
    if w & CANCEL:
        session.clear()
        return say("cancel")
    if session.get("state") == "APPROVAL":
        if is_giving_back(w):
            return sorry("return_wrong_state")
        return sorry("approval")
    feeder, section = parse(heard)
    if session.get("state") == "READBACK":
        if not (w & NEGATIONS or is_giving_back(w)) and (feeder, section) == (session["feeder"], session["section"]):
            session["state"] = "APPROVAL"
            return say("readback_ok")
        session.clear()
        return sorry("mismatch")
    if w & (NEGATIONS | CANCEL):
        return sorry("negation")
    if is_giving_back(w):
        return sorry("not_request")
    if feeder is None or section is None:
        return sorry("missing")
    session.update(state="READBACK", feeder=feeder, section=section)
    return say("readback", feeder=feeder, section=section)


def veto_reply(veto, heard="", language_code="te-IN"):
    """Select the localised reply matching the specific blocking layer/reason."""
    catalog = _catalog(language_code)
    w = set(words(heard or ""))
    if veto == "prism_blocked:negation_or_cancel":
        return catalog["negation"]
    if veto == "prism_blocked:ambiguous":
        return catalog["ambiguous"]
    if veto == "extraction_blocked:intent_not_request":
        if w & (NEGATIONS | CANCEL):
            return catalog["negation"]
        return catalog["not_request"]
    if veto in {"extraction_blocked:disagrees_with_rules", "extraction_blocked:unknown_feeder"}:
        return catalog["mismatch"]
    if veto in {"extraction_blocked:ambiguous_fields", "extraction_blocked:missing_feeder", "extraction_blocked:missing_section"}:
        return catalog["missing"]
    return catalog["blocked"]


def blocked_reason_code(action, heard="", before="IDLE", after="IDLE", language_code="te-IN"):
    """Map an authoritative event action + utterance to a stable UI/API reason code."""
    w = set(words(heard or ""))
    if action == "no_speech":
        return "UNCLEAR_OR_SILENCE"
    if action == "denied":
        return "WRONG_CREW"
    if action == "duplicate_confirmation":
        return "DUPLICATE_CONFIRMATION"
    if action and action.startswith("personality_"):
        return None
    if action == "cancelled" or action == "prism_blocked:negation_or_cancel":
        return "NEGATION_OR_CANCEL"
    if action == "mismatch" or action in {"extraction_blocked:disagrees_with_rules", "extraction_blocked:unknown_feeder"}:
        return "WRONG_OR_CONFLICTING"
    if action == "prism_blocked:ambiguous" or action in {"extraction_blocked:ambiguous_fields", "extraction_blocked:missing_feeder", "extraction_blocked:missing_section"}:
        return "AMBIGUOUS_OR_MISSING"
    if action == "extraction_blocked:intent_not_request":
        return "NEGATION_OR_CANCEL" if (w & (NEGATIONS | CANCEL)) else "NOT_A_NEW_REQUEST"
    if action and action.startswith("extraction_blocked:"):
        return "UNCLEAR_OR_SILENCE"
    if action == "blocked":
        if w & (NEGATIONS | CANCEL):
            return "NEGATION_OR_CANCEL"
        if "?" in (heard or "") or "？" in (heard or "") or (w & QUESTION_WORDS):
            return "QUESTION_NOT_CONFIRMATION"
        if before in ("APPROVAL", "READBACK", "RETURNED") and is_giving_back(w):
            return "RETURN_WRONG_STATE"
        if before in ("RETURNING", "ACTIVE"):
            return "UNCLEAR_OR_SILENCE"
        if is_giving_back(w):
            return "NOT_A_NEW_REQUEST"
        feeder, section = parse(heard or "")
        if feeder is None or section is None:
            return "AMBIGUOUS_OR_MISSING"
        return "UNCLEAR_OR_SILENCE"
    return None


def decide(session, approve):
    if session.get("state") != "APPROVAL":
        return False
    if approve:
        session["state"] = "ACTIVE"
    else:
        session.clear()
    return True
