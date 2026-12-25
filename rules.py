"""Deterministic LC checks. No LLM here: anything unclear is blocked."""
import re

# Made-up feeders. Add the spellings Saaras actually returns as aliases.
FEEDERS = {
    1: ["lotus", "లోటస్"],
    2: ["mango", "మామిడి", "మ్యాంగో"],
    3: ["temple", "టెంపుల్", "గుడి"],
}
NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
           "ఒకటి": 1, "రెండు": 2, "మూడు": 3, "నాలుగు": 4, "ఐదు": 5, "వన్": 1, "టూ": 2, "త్రీ": 3}
NEGATIONS = {"not", "no", "కాదు", "వద్దు", "లేదు"}
# Made-up crew. Add the spellings Saaras actually returns.
CREW = {"Ramesh": ["ramesh", "రమేష్"], "Suresh": ["suresh", "సురేష్"], "Mahesh": ["mahesh", "మహేష్"]}
RETURN = {"return", "రిటర్న్"}
CLEAR = {"clear", "క్లియర్"}
# Words that mean a permit is being given back, so the sentence is never a request or a read-back.
# "clear" is not here: "line clear kavali" is a normal request.
GIVING_BACK = RETURN | {"returned", "returning", "surrender", "వాపస్", "వాపసు"}
CANCEL = {"cancel", "రద్దు", "క్యాన్సిల్"}


def words(text):
    return [str(NUMBERS.get(w, w)) for w in re.split(r"[\s,.?!:;\-]+", text.lower()) if w]


def parse(text):
    """Return (feeder_id, section). Either is None if missing or ambiguous."""
    w = words(text)
    feeders = {i for i, names in FEEDERS.items() if any(n in w for n in names)}
    joined = " ".join(w)
    feeders |= {int(n) for n in re.findall(r"(?:feeder|ఫీడర్) (?:number |నంబర్ )?(\d+)", joined)}
    sections = {int(n) for n in re.findall(r"(?:pole|section|పోల్|సెక్షన్) (?:number |నంబర్ )?(\d+)", joined)}
    feeder = feeders.pop() if len(feeders) == 1 else None
    section = sections.pop() if len(sections) == 1 else None
    return (feeder if feeder in FEEDERS else None), section


def handle(session, heard, crew_names=None):
    """Advance the session and return the Telugu reply."""
    w = set(words(heard))
    if "?" in heard:  # a question is never a confirmation
        return "ఇది ప్రశ్నలా వినిపించింది. మార్పు చేయలేదు. స్పష్టంగా మళ్ళీ చెప్పండి."
    state = session.get("state")
    if state == "ACTIVE":
        if w & RETURN and not w & (NEGATIONS | CANCEL):
            session.update(state="RETURNING", cleared=[])
            return "రిటర్న్ ఆపి ఉంచాను. ప్రతి సిబ్బంది పేరు చెప్పి clear అనండి."
        return "ఈ LC ఇప్పటికే యాక్టివ్‌లో ఉంది. మార్పు చేయలేదు."
    if state == "RETURNING":
        roster = {n: (CREW[n] if n in CREW else [n.lower()]) for n in (crew_names if crew_names is not None else CREW)}
        named = [n for n, aliases in roster.items() if any(x in w for x in aliases)]
        if len(named) != 1 or not w & CLEAR or w & (NEGATIONS | CANCEL):
            return "స్పష్టంగా లేదు. ఒక్కొక్కరి పేరు చెప్పి clear అనండి."
        if named[0] not in session["cleared"]:
            session["cleared"].append(named[0])
        left = [n for n in roster if n not in session["cleared"]]
        if left:
            return f"{named[0]} క్లియర్. ఇంకా మిగిలారు: {', '.join(left)}. LC రిటర్న్ కాలేదు."
        session["state"] = "RETURNED"
        return "అందరూ క్లియర్. LC రిటర్న్ అయింది."
    if state == "RETURNED":
        session.clear()
    if w & CANCEL:
        session.clear()
        return "రద్దు చేశాను. కొత్తగా చెప్పండి."
    if session.get("state") == "APPROVAL":
        return "ఆపరేటర్ అనుమతి కోసం వేచి ఉంది. LC ఇంకా ఇవ్వలేదు."
    feeder, section = parse(heard)
    if session.get("state") == "READBACK":
        if not (w & (NEGATIONS | GIVING_BACK)) and (feeder, section) == (session["feeder"], session["section"]):
            session["state"] = "APPROVAL"
            return "సరిపోయింది. ఆపరేటర్ అనుమతి కోసం పంపాను. LC ఇంకా ఇవ్వలేదు."
        session.clear()
        return "సరిపోలలేదు. అభ్యర్థన ఆపేశాను. మొదటి నుండి చెప్పండి."
    if feeder is None or section is None or w & (NEGATIONS | GIVING_BACK):
        return "ఫీడర్ మరియు పోల్ నంబర్ స్పష్టంగా చెప్పండి."
    session.update(state="READBACK", feeder=feeder, section=section)
    return f"ఫీడర్ {feeder}, పోల్ {section}. ఫీడర్ మరియు పోల్ నంబర్ మళ్ళీ చెప్పండి."


def decide(session, approve):
    """Operator decision. Only a verified request can be decided."""
    if session.get("state") != "APPROVAL":
        return False
    if approve:
        session["state"] = "ACTIVE"
    else:
        session.clear()
    return True
