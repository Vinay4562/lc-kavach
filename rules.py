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
    "చేయొద్దు", "చేయవద్దు", "చేయకండి", "ఇవ్వద్దు", "ఇవ్వకండి", "ఇవ్వదు", "కావొద్దు", "తీసుకోవద్దు", "తీసుకోకండి",
    "vaddu", "vaddhu", "kadu", "kaadu", "ledu", "kaaledu", "kaledu", "avvaledu", "avvadu",
    "cheyoddu", "ivvadu", "cheyakandi", "ivvakandi", "teesukovaddu",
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
    "return_started": "LC वापसी शुरू हो गई है — क्रू पुष्टि की प्रतीक्षा है ({cleared}/{total})। अभी बाकी: {left}। हर कर्मचारी अपना नाम बोलकर क्लियर कहें।",
    "crew_unclear": personality.sorry_reply("crew_unclear", "hi-IN", 0),
    "crew_negation": personality.sorry_reply("crew_negation", "hi-IN", 0),
    "crew_duplicate": personality.sorry_reply("crew_duplicate", "hi-IN", 0, left="{left}"),
    "crew_left": "{name} की पुष्टि दर्ज हुई ({cleared}/{total})। अभी बाकी: {left}। LC वापस नहीं हुई है।",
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
    "return_started": "LC రిటర్న్ ప్రారంభమైంది — సిబ్బంది నిర్ధారణ కోసం వేచి ఉన్నాం ({cleared}/{total}). ఇంకా పెండింగ్: {left}. ప్రతి సిబ్బంది పేరు చెప్పి clear అనండి.",
    "crew_unclear": personality.sorry_reply("crew_unclear", "te-IN", 0),
    "crew_negation": personality.sorry_reply("crew_negation", "te-IN", 0),
    "crew_duplicate": personality.sorry_reply("crew_duplicate", "te-IN", 0, left="{left}"),
    "crew_left": "{name} క్లియర్ ({cleared}/{total}). ఇంకా మిగిలారు: {left}. LC రిటర్న్ కాలేదు.",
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
    "return_started": "LC return requested — waiting for crew confirmations ({cleared}/{total}). Still pending: {left}. Each crew member must say their own name followed by clear.",
    "crew_unclear": personality.sorry_reply("crew_unclear", "en-IN", 0),
    "crew_negation": personality.sorry_reply("crew_negation", "en-IN", 0),
    "crew_duplicate": personality.sorry_reply("crew_duplicate", "en-IN", 0, left="{left}"),
    "crew_left": "{name} confirmed clear ({cleared}/{total}). Still pending: {left}. LC is not returned yet.",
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


def _contains_seq(token_list, phrase):
    n = len(phrase)
    if n == 1:
        return phrase[0] in token_list
    for i in range(len(token_list) - n + 1):
        if tuple(token_list[i:i + n]) == phrase:
            return True
    return False


_STATUS_RETURN_POLICY_WORK = {"work", "పని", "kaam", "काम"}
_STATUS_RETURN_POLICY_RUNNING = {"running", "while", "during", "నడుస్తున్నప్పుడు", "జరుగుతున్నప్పుడు", "chalte", "चलते"}
_STATUS_RETURN_POLICY_ASK = {"చేయొచ్చా", "చేయవచ్చా", "cheyacha", "cheyavacha", "can", "सकते", "सकता"}
_STATUS_RETURN_WORDS = {"return", "రిటర్న్", "రెటర్న్", "వాపస్", "వాపసు", "वापस", "vapas", "wapas"}
_STATUS_APPROVE_WORDS = {"approve", "approved", "ఆమోదం", "ఆమోదించబడిందా", "स्वीकृत", "मंज़ूर", "मंजूर", "अप्रूव"}
_STATUS_PAST_Q_WORDS = {"అయిందా", "అయ్యిందా", "ayinda", "ayyinda", "hua", "hui", "हुआ", "हुई", "అయ్యారా", "ayyara", "ఉందా", "unda"}

_CAN_I_WORK_PHRASES = (
    ("can", "i", "work"), ("can", "we", "work"), ("can", "i", "start"), ("can", "we", "start"),
    ("safe", "to", "work"), ("start", "work"), ("proceed", "work"),
    ("work", "cheyacha"), ("work", "chesukovacha"), ("work", "chesukovaccha"),
    ("start", "cheyacha"), ("start", "chesukovacha"),
    ("pani", "cheyacha"), ("pani", "chesukovacha"), ("pani", "start"),
    ("work", "చేసుకోవచ్చా"), ("work", "చేయొచ్చా"), ("work", "చేయవచ్చా"),
    ("పని", "చేసుకోవచ్చా"), ("పని", "చేయొచ్చా"), ("పని", "చేయవచ్చా"), ("పని", "మొదలుపెట్టొచ్చా"),
    ("kaam", "shuru"), ("kaam", "kar", "sakta"), ("kaam", "kar", "sakte"),
    ("काम", "शुरू"), ("काम", "कर", "सकता"), ("काम", "कर", "सकते"), ("काम", "कर", "सकती"),
)
_WHO_PENDING_PHRASES = (
    ("who", "is", "pending"), ("who", "are", "pending"), ("who", "pending"),
    ("pending", "crew"), ("not", "confirmed"), ("left", "to", "confirm"),
    ("inka", "evaru"), ("evaru", "pending"), ("evaru", "confirm"),
    ("crew", "confirm", "ayyara"), ("andaru", "clear", "ayyara"),
    ("ఎవరు", "పెండింగ్"), ("ఇంకా", "ఎవరు"), ("ఎవరు", "మిగిలారు"),
    ("సిబ్బంది", "నిర్ధారణ"), ("అందరూ", "క్లియర్", "అయ్యారా"), ("అందరూ", "క్లియర్", "అయ్యిందా"),
    ("kaun", "pending"), ("kaun", "baki"), ("kaun", "baaki"),
    ("कौन", "बाकी"), ("कौन", "पेंडिंग"), ("किसने", "पुष्टि"), ("sab", "clear"), ("sabhi", "clear"),
)
_NEW_REQ_NEW_WORDS = {
    "kotha", "kotta", "కొత్త", "inko", "inkoka", "ఇంకో", "ఇంకొక",
    "new", "another", "again", "malli", "mallii", "మళ్ళీ", "మళ్లీ",
    "naya", "nayi", "नया", "नई", "dusra", "doosra", "dusri", "दूसरा", "दूसरी",
    "dobara", "phir", "दोबारा", "फिर",
}
_NEW_REQ_TARGETS = {
    "lc", "lci", "permit", "request",
    "ఎల్సి", "ఎల్సీ", "పర్మిట్", "రిక్వెస్ట్",
    "एलसी", "परमिट", "रिक्वेस्ट", "अनुरोध",
}
_NEW_REQ_ASK_WORDS = {
    "pettoccha", "pettocha", "pettavacha", "pettokovacha", "cheyacha", "cheyoccha", "cheyavacha",
    "adagacha", "adagoccha", "adagavacha", "pettugalana",
    "teesukovacha", "teesukovaccha", "teeskovaacha", "teeskovacha", "theesukovacha", "theesukovaccha",
    "teeyacha", "teeyoccha", "teeyavacha",
    "పెట్టొచ్చా", "పెట్టవచ్చా", "పెట్టుకోవచ్చా", "చేయొచ్చా", "చేయవచ్చా", "అడగొచ్చా", "అడగవచ్చా", "తీయొచ్చా", "పెట్టగలనా",
    "తీసుకోవచ్చా", "తీసుకొవచ్చా", "తీసుకోగలనా",
    "can", "may", "could", "allowed", "possible", "raise",
    "milega", "milegi", "मिलेगा", "मिलेगी",
    "sakta", "sakti", "sakte", "सकता", "सकती", "सकते",
}
_NEW_REQ_TAKE_ASK_WORDS = {
    "teesukovacha", "teesukovaccha", "teeskovaacha", "teeskovacha", "theesukovacha", "theesukovaccha",
    "teeyacha", "teeyoccha", "teeyavacha",
    "తీసుకోవచ్చా", "తీసుకొవచ్చా", "తీయొచ్చా", "తీసుకోగలనా",
}
_NEW_REQ_EN_TAKE_VERBS = {"take", "get", "request"}
_NEW_REQ_EN_MODALS = {"can", "may", "could"}
_NEW_REQ_HI_TAKE_VERBS = {"le", "ले"}
_NEW_REQ_HI_MODALS = {"sakta", "sakti", "sakte", "सकता", "सकती", "सकते"}
_NEW_REQ_BARE_PHRASES = (
    ("another", "permit"),
    ("another", "lc"),
    ("request", "again"),
)
_FEEDER_LABEL_WORDS = {"feeder", "ఫీడర్", "ఫిడర్", "फीडर", "फिडर"}
_FEEDER_NAME_WORDS = {a for names in FEEDERS.values() for a in names}
_FEEDER_STATUS_WORDS = {
    "status", "స్థితి", "స్టేటస్", "स्टेटस", "स्थिति", "state",
    "charge", "charged", "ఛార్జ్", "चार्ज", "off", "live",
}
_FEEDER_Q_WORDS = {
    "enti", "ఏంటి", "ఏమిటి", "kya", "क्या", "unda", "ఉందా",
    "hai", "है", "is", "any", "info", "details", "on", "check",
}
_FEEDER_IMPERATIVE_WORDS = {"karo", "करो", "करें", "chey", "cheyandi", "చేయండి", "చేయి", "close", "క్లోజ్", "क्लोज"}
_LINE_CHARGE_WORDS = {"charge", "charged", "ఛార్జ్", "चार्ज"}


def extract_feeder_query_target(heard):
    """Extract (known_feeder_id, unknown_feeder_number) from a feeder status question."""
    token_list = words(heard or "")
    for i, tok in enumerate(token_list):
        if tok in _FEEDER_LABEL_WORDS or tok.startswith(("फी", "फि")):
            cur = i + 1
            if cur < len(token_list) and token_list[cur] in {"number", "నంబర్", "नंबर", "no"}:
                cur += 1
            if cur < len(token_list) and token_list[cur].isdigit():
                num = int(token_list[cur])
                return (num, None) if num in FEEDERS else (None, num)
    for fid, names in FEEDERS.items():
        if any(n in token_list for n in names):
            return (fid, None)
    return (None, None)


def is_line_charge_question(heard):
    return bool(set(words(heard or "")) & _LINE_CHARGE_WORDS)


_STATUS_PHRASES = (
    ("is", "lc", "approved"), ("is", "permit", "approved"), ("is", "lc", "active"),
    ("has", "lc", "returned"), ("is", "lc", "returned"),
    ("lc", "status"), ("permit", "status"), ("lci", "status"),
    ("status", "enti"), ("stiti", "enti"), ("status", "kya"),
    ("స్థితి", "ఏంటి"), ("స్టేటస్", "ఏంటి"), ("स्टेटस", "क्या"), ("स्थिति", "क्या"),
    ("permit", "unda"), ("lc", "unda"), ("active", "unda"),
    ("పర్మిట్", "ఉందా"), ("lc", "ఉందా"), ("lci", "ఉందా"),
    ("kab", "approve"), ("कब", "स्वीकृत"), ("कब", "अप्रूव"),
    ("permit", "hai", "kya"),
)


def classify_status_query(heard, state="IDLE", crew_names=None):
    """Classify a read-only permit status, return-policy, or new-request policy question.

    Returns 'return_policy', 'new_request_policy', 'can_i_work', 'who_pending', 'status', or None.
    Safety invariants:
    - Never matches negated LC commands/confirmations (e.g., 'Ramesh clear kaaledu', 'kotha LC vaddu').
    - Never matches single-person crew-confirmation questions (e.g., 'Ramesh clear ayyada?').
    """
    token_list = words(heard or "")
    if not token_list:
        return None
    w = set(token_list)
    if w & (NEGATIONS | CANCEL):
        return None
    roster = {n: (CREW[n] if n in CREW else [n.lower()]) for n in (crew_names if crew_names is not None else CREW)}
    named = [n for n, aliases in roster.items() if any(x in w for x in aliases)]
    # A question naming a crew member + clear (e.g. "Ramesh clear ayyada?") is a
    # confirmation attempt / question-not-confirmation, NOT a status query.
    if named and (w & CLEAR):
        return None
    # 1. Return-while-working policy guidance.
    if (w & _STATUS_RETURN_POLICY_WORK) and (w & _STATUS_RETURN_WORDS) and (
        (w & _STATUS_RETURN_POLICY_RUNNING) or (w & _STATUS_RETURN_POLICY_ASK)
    ):
        return "return_policy"
    # 2. Can I raise / take a new LC or another permit? (Read-only guidance; never creates a permit.)
    if (w & _NEW_REQ_NEW_WORDS) and (w & _NEW_REQ_TARGETS) and (w & _NEW_REQ_ASK_WORDS):
        return "new_request_policy"
    if not (w & {"kavali", "కావాలి", "chahiye", "चाहिए"}):
        if (w & _NEW_REQ_TARGETS) and (w & _NEW_REQ_TAKE_ASK_WORDS):
            return "new_request_policy"
        if (w & _NEW_REQ_TARGETS) and (w & _NEW_REQ_HI_TAKE_VERBS) and (w & _NEW_REQ_HI_MODALS):
            return "new_request_policy"
        if (w & _NEW_REQ_TARGETS) and (w & _NEW_REQ_EN_TAKE_VERBS) and (w & _NEW_REQ_EN_MODALS) and (
            ("?" in (heard or "")) or ("i" in w) or ("we" in w) or ("now" in w)
        ):
            return "new_request_policy"
        if any(_contains_seq(token_list, p) for p in _NEW_REQ_BARE_PHRASES):
            return "new_request_policy"
    # 2b. Feeder status / permit-on-feeder / line-charge questions (never mutates state).
    # Imperative close/return commands (e.g. 'Feeder 2 pole 5 बंद करो') must NOT match.
    has_feeder_ref = bool((w & _FEEDER_LABEL_WORDS) or (w & _FEEDER_NAME_WORDS) or any(t.startswith(("फी", "फि")) for t in token_list))
    if has_feeder_ref and not (w & _FEEDER_IMPERATIVE_WORDS) and (
        (w & _FEEDER_STATUS_WORDS)
        or ((w & {"band", "బంద్", "बंद"}) and ((w & _FEEDER_Q_WORDS) or "?" in (heard or "") or "？" in (heard or "")))
        or ((w & {"permit", "పర్మిట్", "परमिट", "lc", "lci", "ఎల్సి", "ఎల్సీ", "एलसी"}) and (w & _FEEDER_Q_WORDS))
    ):
        return "feeder_status"
    if (w & {"line", "లైన్", "लाइन"}) and (w & _LINE_CHARGE_WORDS) and (
        (w & _FEEDER_Q_WORDS) or "?" in (heard or "") or "？" in (heard or "")
    ):
        return "feeder_status"
    # 3. Who is pending / crew confirmation status.
    if any(_contains_seq(token_list, p) for p in _WHO_PENDING_PHRASES):
        return "who_pending"
    # 3. Can I start / do work? (Explicit YES only in ACTIVE; NO in all other states.)
    if any(_contains_seq(token_list, p) for p in _CAN_I_WORK_PHRASES):
        return "can_i_work"
    # 4. General permit status / approved? / returned? (including Saaras 'LCI return అయిందా?').
    if any(_contains_seq(token_list, p) for p in _STATUS_PHRASES):
        return "status"
    if (w & _STATUS_APPROVE_WORDS) and (w & _STATUS_PAST_Q_WORDS):
        return "status"
    if (w & _STATUS_RETURN_WORDS) and (w & _STATUS_PAST_Q_WORDS):
        return "status"
    return None


def classify_personality(heard, crew_names=None):
    """Return a non-LC personality intent ONLY when no LC signal is present,
    except read-only help/identity/how-to-use questions mentioning LC/app terms."""
    token_list = words(heard or "")
    if not token_list:
        return None
    w = set(token_list)
    roster = {n: (CREW[n] if n in CREW else [n.lower()]) for n in (crew_names if crew_names is not None else CREW)}
    named = [n for n, aliases in roster.items() if any(x in w for x in aliases)]
    feeder, section = parse(heard or "")
    has_want_word = bool(w & {"kavali", "కావాలి", "chahiye", "चाहिए"})
    if (
        not (w & (NEGATIONS | CANCEL))
        and not (named and (w & CLEAR))
        and feeder is None
        and section is None
        and (not has_want_word or personality.has_help_how_cue(token_list))
        and personality.is_help_or_identity(token_list, heard)
    ):
        # Preserve electrical how-to safety redirect (e.g. "how to isolate breaker", "ab switch").
        if personality.has_electrical_term(token_list) and (
            (w & personality.ELECTRICAL_HOWTO_CUES) or "?" in (heard or "") or "？" in (heard or "")
        ):
            return "electrical_redirect"
        return "identity"
    if has_lc_signal(w, heard, crew_names):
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


def handle(session, heard, crew_names=None, language_code="te-IN", tracker=None,
           user_key="default", permit_info=None, viewer_role="lineman"):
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

    # Read-only status-query & return-policy guidance intents run AFTER negation/crew-confirmation
    # exclusion inside classify_status_query() and BEFORE generic '?' blocking. Never mutates state.
    sq_kind = classify_status_query(heard, state or "IDLE", crew_names)
    if sq_kind is not None:
        info = dict(permit_info) if permit_info else {
            "id": session.get("id"),
            "feeder_id": session.get("feeder"),
            "feeder_name": FEEDERS.get(session.get("feeder"), [None])[0] if session.get("feeder") in FEEDERS else None,
            "section": session.get("section"),
            "state": state or "IDLE",
            "cleared_count": len(session.get("cleared", [])),
            "total_count": len(roster),
            "pending_names": [n for n in roster if n not in session.get("cleared", [])],
        }
        return personality.status_answer(
            sq_kind, state or "IDLE", language_code=language_code,
            permit_info=info, viewer_role=viewer_role,
        )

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
            pending_list = list(roster)
            display_left = (
                ", ".join({"Ramesh": "रमेश", "Suresh": "सुरेश", "Mahesh": "महेश"}.get(n, n) for n in pending_list)
                if language_code == "hi-IN" else ", ".join(pending_list)
            ) or "—"
            return say("return_started", cleared=0, total=len(roster), left=display_left)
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
            return say("crew_left", name=display_name, left=display_left,
                       cleared=len(session["cleared"]), total=len(roster))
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
    if action and (action.startswith("personality_") or action == "status_query"):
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
