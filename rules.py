"""Deterministic LC checks for Telugu, English and Hindi. No LLM decides state."""
import re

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
    "question": "यह सवाल जैसा सुनाई दिया। कोई बदलाव नहीं किया गया। कृपया स्पष्ट रूप से दोबारा बोलें।",
    "active": "यह LC पहले से सक्रिय है। कोई बदलाव नहीं किया गया।",
    "return_started": "LC वापसी रोककर रखी गई है। हर कर्मचारी अपना नाम बोलकर क्लियर की पुष्टि करे।",
    "crew_unclear": "बात स्पष्ट नहीं है। हर कर्मचारी अपना नाम बोलकर क्लियर की पुष्टि करे।",
    "crew_negation": "आपने कहा कि आप अभी क्लियर नहीं हैं या रद्द कर रहे हैं। पुष्टि दर्ज नहीं हुई और LC वापस नहीं हुई है।",
    "crew_left": "{name} की पुष्टि दर्ज हुई। अभी बाकी: {left}। LC वापस नहीं हुई है।",
    "all_clear": "सभी कर्मचारियों की पुष्टि दर्ज हुई। LC वापसी प्रक्रिया पूरी हुई।",
    "cancel": "अनुरोध रद्द किया गया। नया अनुरोध स्पष्ट रूप से बताएं।",
    "approval": "ऑपरेटर की अनुमति का इंतज़ार है। LC अभी जारी नहीं हुई है।",
    "readback_ok": "विवरण मेल खाते हैं। अनुरोध ऑपरेटर की अनुमति के लिए भेजा गया है। LC अभी जारी नहीं हुई है।",
    "mismatch": "विवरण मेल नहीं खाते। अनुरोध रोक दिया गया है। कृपया शुरुआत से दोबारा बताएं।",
    "missing": "कृपया फीडर और पोल नंबर स्पष्ट रूप से बताएं।",
    "negation": "आपने कहा कि LC नहीं चाहिए या रद्द करनी है। कोई परमिट नहीं बनाया गया।",
    "not_request": "यह नया LC अनुरोध नहीं है। कोई परमिट नहीं बनाया गया।",
    "ambiguous": "अनुरोध अस्पष्ट है। कोई बदलाव नहीं किया गया। कृपया फीडर और पोल नंबर स्पष्ट रूप से दोबारा बताएं।",
    "silence": "आवाज़ सुनाई नहीं दी। कृपया दोबारा बोलें।",
    "readback": "फीडर {feeder}, पोल {section}। कृपया फीडर और पोल नंबर दोबारा बोलें।",
    "blocked": "अनुरोध की पुष्टि नहीं हो सकी। कोई बदलाव नहीं किया गया। फीडर और पोल नंबर स्पष्ट रूप से दोबारा बताएं।",
}
TE = {
    "question": "ఇది ప్రశ్నలా వినిపించింది. మార్పు చేయలేదు. స్పష్టంగా మళ్ళీ చెప్పండి.",
    "active": "ఈ LC ఇప్పటికే యాక్టివ్‌లో ఉంది. మార్పు చేయలేదు.",
    "return_started": "రిటర్న్ ఆపి ఉంచాను. ప్రతి సిబ్బంది పేరు చెప్పి clear అనండి.",
    "crew_unclear": "స్పష్టంగా లేదు. ఒక్కొక్కరి పేరు చెప్పి clear అనండి.",
    "crew_negation": "మీరు ఇంకా క్లియర్ కాలేదని లేదా రద్దు అని చెప్పారు. నిర్ధారణ నమోదు కాలేదు, LC రిటర్న్ కాలేదు.",
    "crew_left": "{name} క్లియర్. ఇంకా మిగిలారు: {left}. LC రిటర్న్ కాలేదు.",
    "all_clear": "అందరూ క్లియర్. LC రిటర్న్ అయింది.",
    "cancel": "రద్దు చేశాను. కొత్తగా చెప్పండి.",
    "approval": "ఆపరేటర్ అనుమతి కోసం వేచి ఉంది. LC ఇంకా ఇవ్వలేదు.",
    "readback_ok": "సరిపోయింది. ఆపరేటర్ అనుమతి కోసం పంపాను. LC ఇంకా ఇవ్వలేదు.",
    "mismatch": "సరిపోలలేదు. అభ్యర్థన ఆపేశాను. మొదటి నుండి చెప్పండి.",
    "missing": "ఫీడర్ మరియు పోల్ నంబర్ స్పష్టంగా చెప్పండి.",
    "negation": "మీరు LC అవసరం లేదు లేదా రద్దు అని చెప్పారు. కొత్త పర్మిట్ సృష్టించలేదు.",
    "not_request": "ఇది కొత్త LC అభ్యర్థన కాదు. కొత్త పర్మిట్ సృష్టించలేదు.",
    "ambiguous": "అభ్యర్థన స్పష్టంగా లేదు. ఏమీ మారలేదు. దయచేసి ఫీడర్ మరియు పోల్ నంబర్ స్పష్టంగా మళ్ళీ చెప్పండి.",
    "silence": "వినపడలేదు. మళ్ళీ చెప్పండి.",
    "readback": "ఫీడర్ {feeder}, పోల్ {section}. ఫీడర్ మరియు పోల్ నంబర్ మళ్ళీ చెప్పండి.",
    "blocked": "అభ్యర్థనను నిర్ధారించలేకపోయాను. ఏమీ మారలేదు. ఫీడర్, పోల్ నంబర్ స్పష్టంగా మళ్ళీ చెప్పండి.",
}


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

def handle(session, heard, crew_names=None, language_code="te-IN"):
    catalog = HI if language_code == "hi-IN" else TE
    w = set(words(heard))
    def say(key, **values):
        return catalog[key].format(**values)
    if "?" in heard or "？" in heard or (w & QUESTION_WORDS):
        # Cancel an incomplete request/read-back, but preserve RETURNING so a
        # question cannot erase the permit workflow or crew confirmation state.
        if session.get("state") == "READBACK":
            session.clear()
        return say("question")
    state = session.get("state")
    if state == "ACTIVE":
        if is_return_phrase(w) and not w & (NEGATIONS | CANCEL):
            session.update(state="RETURNING", cleared=[])
            return say("return_started")
        return say("active")
    if state == "RETURNING":
        roster = {n: (CREW[n] if n in CREW else [n.lower()]) for n in (crew_names if crew_names is not None else CREW)}
        named = [n for n, aliases in roster.items() if any(x in w for x in aliases)]
        if w & (NEGATIONS | CANCEL):
            return say("crew_negation")
        allowed = CLEAR | CONFIRM_WORDS | {a for aliases in roster.values() for a in aliases}
        if len(named) != 1 or not w & CLEAR or w - allowed:
            return say("crew_unclear")
        if named[0] not in session["cleared"]:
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
        return say("approval")
    feeder, section = parse(heard)
    if session.get("state") == "READBACK":
        if not (w & NEGATIONS or is_giving_back(w)) and (feeder, section) == (session["feeder"], session["section"]):
            session["state"] = "APPROVAL"
            return say("readback_ok")
        session.clear()
        return say("mismatch")
    if w & (NEGATIONS | CANCEL):
        return say("negation")
    if is_giving_back(w):
        return say("not_request")
    if feeder is None or section is None:
        return say("missing")
    session.update(state="READBACK", feeder=feeder, section=section)
    return say("readback", feeder=feeder, section=section)


def veto_reply(veto, heard="", language_code="te-IN"):
    """Select the localised reply matching the specific blocking layer/reason."""
    catalog = HI if language_code == "hi-IN" else TE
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
