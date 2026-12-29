"""Deterministic voice personality layer for LC Kavach (no LLM wording, no state mutation).

Provides reviewed Telugu (te-IN), Hindi (hi-IN), and English (en-IN) templates for:
- Identity ("who are you?" / job / help), with shorter repeat answer and RETURNING reminder
- Greeting ("namaste" / "hello" / "bagunnara") with short identity + LC offer
- Polite LC-only refusal for non-LC small talk (6+ varied templates per language, deterministic
  non-repeating rotation, escalation at 1-2 / 3-4 / 5+, reset on LC action or identity answer)
- Electrical how-to safety redirect (zero switching/isolating/earthing/energizing instructions)
- Calm firm refusal for abusive/unsafe requests (no retaliation wording)
- Congratulations / encouragement / well-done messages for approval, read-back, and RETURNED
- Varied respectful sorry openers for blocked/rejected outcomes

Safety invariants:
- Never modifies permit state, crew confirmation progress, or authorization.
- Strict LC parsing, negation, and question guards in rules.py always run first.
- All outputs are deterministic templates; zero external calls or randomness.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass

SUPPORTED_LANGS = ("te-IN", "hi-IN", "en-IN")


def _lang_key(language_code: str | None) -> str:
    if language_code == "hi-IN":
        return "hi-IN"
    if language_code == "en-IN":
        return "en-IN"
    return "te-IN"


# ---------------------------------------------------------------------------
# Trigger vocabularies (checked ONLY after strict LC/negation/question guards
# when classifying non-LC personality utterances).
# ---------------------------------------------------------------------------

IDENTITY_PHRASES = (
    ("who", "are", "you"),
    ("who", "r", "u"),
    ("what", "is", "your", "name"),
    ("what", "is", "your", "job"),
    ("your", "job"),
    ("your", "role"),
    ("what", "do", "you", "do"),
    ("what", "can", "you", "do"),
    ("introduce", "yourself"),
    ("about", "yourself"),
    ("nuvvu", "evaru"),
    ("meeru", "evaru"),
    ("nuvu", "evaru"),
    ("nee", "peru"),
    ("mee", "peru"),
    ("nee", "pani"),
    ("em", "chestavu"),
    ("emi", "chestavu"),
    ("em", "cheyagalavu"),
    ("నువ్వు", "ఎవరు"),
    ("మీరు", "ఎవరు"),
    ("నీ", "పేరు"),
    ("మీ", "పేరు"),
    ("నీ", "పని"),
    ("ఏం", "చేస్తావు"),
    ("ఏమి", "చేస్తావు"),
    ("ఏం", "చేయగలవు"),
    ("tum", "kaun", "ho"),
    ("aap", "kaun", "hain"),
    ("aap", "kaun", "ho"),
    ("tera", "naam"),
    ("aapka", "naam"),
    ("tumhara", "naam"),
    ("tumhara", "kaam"),
    ("aapka", "kaam"),
    ("kya", "karte", "ho"),
    ("kya", "karti", "ho"),
    ("kya", "kar", "sakte"),
    ("तुम", "कौन", "हो"),
    ("आप", "कौन", "हैं"),
    ("आप", "कौन", "हो"),
    ("तुम्हारा", "नाम"),
    ("आपका", "नाम"),
    ("तुम्हारा", "काम"),
    ("आपका", "काम"),
    ("क्या", "करते", "हो"),
    ("क्या", "करती", "हो"),
    ("क्या", "कर", "सकते"),
)

IDENTITY_SINGLE = {
    "help", "sahayam", "సహాయం", "మదద్", "madad", "मदद", "सहायता", "identity",
    "usage", "benefit", "benefits", "guide", "tutorial",
    "upayogam", "ఉపయోగం", "లాభం", "fayda", "faida", "फायदा", "लाभ",
}

HELP_PHRASES = (
    # English
    ("how", "to", "use"),
    ("how", "do", "i", "use"),
    ("how", "should", "i", "use"),
    ("how", "can", "i", "use"),
    ("how", "use"),
    ("how", "does", "this", "work"),
    ("how", "it", "works"),
    ("how", "to", "proceed"),
    ("how", "proceed"),
    ("how", "should", "i", "proceed"),
    ("how", "to", "start"),
    ("how", "to", "request"),
    ("how", "to", "return"),
    ("what", "is", "the", "benefit"),
    ("what", "is", "the", "use"),
    ("benefit", "of"),
    ("use", "of"),
    ("what", "should", "i", "do"),
    ("steps", "to"),
    ("guide", "me"),
    # Telugu (romanized + script)
    ("ela", "vadali"),
    ("ela", "use"),
    ("ela", "proceed"),
    ("proceed", "ela"),
    ("ela", "cheyali"),
    ("ela", "cheyyali"),
    ("ela", "adagali"),
    ("ela", "return"),
    ("ye", "vidhanga"),
    ("e", "vidhanga"),
    ("use", "cheyali"),
    ("use", "cheyyali"),
    ("use", "చేయాలి"),
    ("ఏ", "విధంగా"),
    ("upayogam", "enti"),
    ("labham", "enti"),
    ("use", "enti"),
    ("benefit", "enti"),
    ("benefits", "enti"),
    ("steps", "enti"),
    ("em", "cheyali"),
    ("emi", "cheyali"),
    ("ఎలా", "వాడాలి"),
    ("ఎలా", "ప్రొసీడ్"),
    ("ఎలా", "చేయాలి"),
    ("ఎలా", "అడగాలి"),
    ("ఎలా", "రిటర్న్"),
    ("ఉపయోగం", "ఏంటి"),
    ("లాభం", "ఏంటి"),
    ("విధానం", "ఏంటి"),
    ("ఏం", "చేయాలి"),
    ("ఏమి", "చేయాలి"),
    ("సహాయం", "చేయండి"),
    # Hindi (romanized + script)
    ("kaise", "use"),
    ("kaise", "istemal"),
    ("kaise", "kare"),
    ("kaise", "karein"),
    ("kaise", "badhein"),
    ("aage", "kaise"),
    ("kis", "tarah"),
    ("किस", "तरह"),
    ("kya", "fayda"),
    ("kya", "faida"),
    ("kya", "labh"),
    ("kya", "upayog"),
    ("kya", "karna", "hai"),
    ("kya", "karoon"),
    ("kya", "karen"),
    ("कैसे", "उपयोग"),
    ("कैसे", "इस्तेमाल"),
    ("कैसे", "करें"),
    ("कैसे", "करे"),
    ("आगे", "कैसे"),
    ("क्या", "फायदा"),
    ("क्या", "लाभ"),
    ("क्या", "उपयोग"),
    ("क्या", "करना", "है"),
    ("कदम", "क्या"),
)

GREETING_TOKENS = {
    "hi", "hello", "hey", "namaste", "namaskar", "namaskaram", "salaam", "salam",
    "bagunnara", "bagunnava", "vanakkam",
    "నమస్తే", "నమస్కారం", "బాగున్నారా", "బాగున్నావా", "హలో", "హాయ్",
    "नमस्ते", "नमस्कार", "प्रणाम", "सलाम", "हेलो", "हाय",
}

GREETING_PHRASES = (
    ("good", "morning"),
    ("good", "afternoon"),
    ("good", "evening"),
    ("how", "are", "you"),
    ("ela", "unnaru"),
    ("ela", "unnava"),
    ("ఎలా", "ఉన్నారు"),
    ("ఎలా", "ఉన్నావు"),
    ("kaise", "ho"),
    ("kaise", "hain"),
    ("kaisi", "ho"),
    ("कैसे", "हो"),
    ("कैसे", "हैं"),
    ("कैसी", "हो"),
    ("कैसी", "हैं"),
    ("శుభోదయం",),
    ("शुभ", "प्रभात"),
)

GRATITUDE_TOKENS = {
    "thanks", "thankyou", "dhanyavadalu", "dhanyavaadalu", "dhanyawad", "dhanyavad",
    "shukriya", "shukria", "bye", "goodbye", "alvida", "vellostanu", "vellosthanu",
    "ధన్యవాదాలు", "ధన్యవాదములు", "వెళ్లొస్తాను", "వెళ్ళొస్తాను",
    "शुक्रिया", "धन्यवाद", "अलविदा",
}

GRATITUDE_PHRASES = (
    ("thank", "you"),
    ("see", "you"),
    ("good", "night"),
    ("good", "bye"),
    ("shubha", "ratri"),
    ("shubh", "ratri"),
    ("శుభ", "రాత్రి"),
    ("शुभ", "रात्रि"),
    ("take", "care"),
)

GRATITUDE_REPLY = {
    "te-IN": (
        "ధన్యవాదాలు సార్, దయచేసి జాగ్రత్తగా ఉండండి. ఎప్పుడు LC కావాలన్నా నేను అందుబాటులో ఉంటాను. వెళ్లొస్తాను సార్.",
        "ధన్యవాదాలు సార్, మీ భద్రతే మాకు ముఖ్యం. మళ్ళీ LC అవసరమైనప్పుడు పిలవండి. జాగ్రత్తగా వెళ్ళండి సార్.",
        "LC Kavach సురక్షితంగా వాడినందుకు ధన్యవాదాలు సార్. ఎప్పుడైనా LC సహాయం కోసం సిద్ధంగా ఉన్నాను.",
    ),
    "hi-IN": (
        "धन्यवाद सर, कृपया सुरक्षित रहें। जब भी LC की ज़रूरत हो, मैं यहाँ हूँ। अलविदा सर।",
        "आपका धन्यवाद सर। काम में पूरा ध्यान और सुरक्षा रखें — अगली बार LC के लिए मैं तैयार हूँ।",
        "LC Kavach का सुरक्षित उपयोग करने के लिए धन्यवाद सर। सुरक्षित रहें, फिर मिलते हैं।",
    ),
    "en-IN": (
        "Thank you sir, please stay safe. Whenever you need LC, I am here. Goodbye sir.",
        "You are welcome sir. Take care out in the field, and call whenever you need an LC. Goodbye sir.",
        "Thank you for using LC Kavach safely, sir. Have a safe day — ready whenever you need LC again.",
    ),
}

ELECTRICAL_TERMS = {
    "switch", "switching", "breaker", "isolator", "isolate", "isolating", "isolation",
    "earth", "earthing", "grounding", "energize", "energise", "charging", "charge",
    "transformer", "relay", "busbar", "substation", "voltage", "current", "ampere",
    "trip", "tripping", "megger", "discharge", "rod", "vcb", "ocb", "ct", "pt",
    "స్విచ్", "బ్రేకర్", "ఎర్తింగ్", "ట్రాన్స్ఫార్మర్", "ట్రాన్స్‌ఫార్మర్", "వోల్టేజ్", "కరెంట్", "ఐసోలేట్",
    "स्विच", "ब्रेकर", "अर्थिंग", "ट्रांसफार्मर", "ट्रांसफॉर्मर", "वोल्टेज", "करंट", "आइसोलेट", "चार्जिंग",
}

ELECTRICAL_HOWTO_CUES = {
    "how", "why", "steps", "procedure", "teach", "explain", "guide", "manual",
    "ela", "eppudu", "enduku", "cheppu", "cheppandi", "ఎలా", "ఎందుకు", "చెప్పు", "చెప్పండి", "వివరించండి",
    "kaise", "kyun", "batao", "bataiye", "कैसे", "क्यों", "बताओ", "बताइए", "तरीका",
}

# Polite calm-refusal triggers for abusive or unsafe-bypass requests.
# Kept intentionally compact and non-exhaustive; never echoed back or retaliated against.
ABUSE_TOKENS = {
    "idiot", "stupid", "fool", "shut", "useless", "nonsense", "damn", "bloody",
    "pichoda", "pichi", "vedhava", "donga", "munda",
    "పిచ్చోడా", "వెధవ", "దొంగ", "చెత్త",
    "bewakoof", "pagal", "ullu", "bakwas", "gali",
    "बेवकूफ", "पागल", "उल्लू", "बकवास", "निकम्मा",
}

UNSAFE_BYPASS_PHRASES = (
    ("bypass", "crew"),
    ("skip", "crew"),
    ("skip", "readback"),
    ("fake", "confirm"),
    ("force", "return"),
    ("auto", "approve"),
    ("charge", "line"),
    ("energize", "now"),
)

# ---------------------------------------------------------------------------
# Reviewed deterministic templates in Telugu, Hindi, and English.
# ---------------------------------------------------------------------------

IDENTITY_FULL = {
    "te-IN": (
        "నమస్కారం సార్, నేను LC Kavach — మీ భద్రతా సహాయకుడిని. "
        "మీ భాషలోనే సురక్షితంగా LC అభ్యర్థన మరియు రిటర్న్ చేయడానికి సహాయం చేస్తాను; "
        "సిబ్బంది అందరూ లైన్ నుండి సురక్షితంగా దిగామని నిర్ధారించే వరకు రిటర్న్ ఆపుతాను. "
        "విధానం: ఫీడర్ మరియు పోల్ నంబర్ స్పష్టంగా చెప్పండి, రీడ్-బ్యాక్ నిర్ధారించండి, "
        "ఆపరేటర్ అనుమతి కోసం ఆగండి, పని తర్వాత రిటర్న్ అడిగి ప్రతి సిబ్బంది వ్యక్తిగతంగా నిర్ధారించాలి."
    ),
    "hi-IN": (
        "नमस्ते सर, मैं LC Kavach हूं — आपका सुरक्षा सहायक। "
        "मैं आपकी भाषा में सुरक्षित LC अनुरोध और वापसी में मदद करता हूं और "
        "हर कर्मचारी के लाइन से दूर होने की पुष्टि तक वापसी रोकता हूं। "
        "कदम: फीडर और पोल नंबर साफ़ बोलें, रीड-बैक की पुष्टि करें, ऑपरेटर की अनुमति का इंतज़ार करें, "
        "फिर वापसी शुरू कर हर कर्मचारी से अलग-अलग पुष्टि लें।"
    ),
    "en-IN": (
        "I am LC Kavach, your safety assistant. I help you raise and return an LC safely "
        "in your language, blocking return until every crew member confirms they are off the line. "
        "Steps: say feeder and pole clearly, confirm the exact read-back, wait for operator approval, "
        "then initiate return and have each crew member confirm personally."
    ),
}

IDENTITY_SHORT = {
    "te-IN": "నేను LC Kavach — LC అభ్యర్థన, అనుమతి మరియు రిటర్న్, సురక్షితంగా. అదే నా పని సార్.",
    "hi-IN": "मैं LC Kavach हूं — LC अनुरोध, अनुमति और वापसी, सुरक्षित रूप से। यही मेरा काम है सर।",
    "en-IN": "I am LC Kavach — LC request, approval and return, safely. That is my job, sir.",
}

GREETING_REPLY = {
    "te-IN": (
        "నమస్కారం సార్! నేను LC Kavach — LC అభ్యర్థన, అనుమతి మరియు రిటర్న్ కోసం మీ సహాయకుడిని. "
        "LC కావాలంటే ఫీడర్ మరియు పోల్ నంబర్ చెప్పండి."
    ),
    "hi-IN": (
        "नमस्ते सर! मैं LC Kavach हूं — LC अनुरोध, अनुमति और वापसी के लिए आपका सहायक। "
        "LC चाहिए तो कृपया फीडर और पोल नंबर बताएं।"
    ),
    "en-IN": (
        "Hello sir! I am LC Kavach, your LC request, approval and return assistant. "
        "Tell me the feeder and pole number whenever you need an LC."
    ),
}

# 6 varied polite LC-only refusal templates per language (never repeat consecutively).
REFUSAL_FULL = {
    "te-IN": (
        "క్షమించండి సార్, నేను LC అభ్యర్థన మరియు LC రిటర్న్ కోసం మాత్రమే సహాయం చేస్తాను. దయచేసి మీ ఫీడర్ మరియు పోల్ నంబర్ చెప్పండి.",
        "మన్నించండి సార్, నా ఒక్క పని మీ భద్రత మరియు LC ప్రక్రియ మాత్రమే. ఇతర విషయాలకు ఆపరేటర్‌ను అడగండి.",
        "క్షమించండి సార్, వేరే మాటలు మాట్లాడితే ధ్యానం చెదిరి లైన్‌మన్ ప్రాణానికి ప్రమాదం కలుగుతుంది. LC పని ఉంటే చెప్పండి.",
        "దయచేసి మన్నించండి సార్, ఇతర అంశాలపై నాకు అధికారం లేదు. సురక్షిత LC అభ్యర్థన లేదా రిటర్న్ కోసం సిద్ధంగా ఉన్నాను.",
        "క్షమించండి సార్, ఏకాగ్రత ఉంటేనే సిబ్బంది సురక్షితంగా ఉంటారు. నేను కేవలం LC అభ్యర్థన, అనుమతి, రిటర్న్ సహాయకుడిని.",
        "మన్నించండి సార్, సాధారణ సంభాషణ నా పని కాదు. మీకు LC కావాల్సినప్పుడు లేదా రిటర్న్ చేయాల్సినప్పుడు వెంటనే చెప్పండి.",
    ),
    "hi-IN": (
        "माफ़ कीजिए सर, मैं केवल LC अनुरोध और LC वापसी में मदद करता हूं। कृपया अपना फीडर और पोल नंबर बताएं।",
        "क्षमा कीजिए सर, मेरी एक ही ज़िम्मेदारी आपकी सुरक्षा और LC प्रक्रिया है। बाकी बातों के लिए कृपया ऑपरेटर से पूछें।",
        "माफ़ कीजिए सर, ध्यान भटकने से लाइनमैन की जान को खतरा हो सकता है। LC से जुड़ा काम हो तो बताइए।",
        "कृपया क्षमा करें सर, अन्य विषयों पर मैं मदद नहीं कर सकता। सुरक्षित LC अनुरोध या वापसी के लिए मैं तैयार हूं।",
        "माफ़ कीजिए सर, पूरा ध्यान रखने से ही टीम सुरक्षित रहती है। मैं केवल LC अनुरोध, अनुमति और वापसी का सहायक हूं।",
        "क्षमा कीजिए सर, सामान्य बातचीत मेरा काम नहीं है। जब भी LC चाहिए या वापस करनी हो, स्पष्ट बताएं।",
    ),
    "en-IN": (
        "Sorry sir, I help only with LC request and return. Please share your feeder and pole number when ready.",
        "Excuse me sir, your safety and the LC workflow are my only job. Please ask the operator for other matters.",
        "Sorry sir, distraction can risk a lineman's life. Let us stay focused on LC request or return only.",
        "Forgive me sir, I am not able to help with general talk. I am ready whenever you need an LC action.",
        "Sorry sir, focus keeps the crew alive. I handle only LC request, approval tracking, and return.",
        "Pardon me sir, I assist strictly with LC workflow steps. Please tell me if you need an LC request or return.",
    ),
}

# Shorter templates for refusal attempts 3–4 in the same streak.
REFUSAL_SHORT = {
    "te-IN": (
        "క్షమించండి సార్, LC పని మాత్రమే చెప్పండి — ఫీడర్, పోల్ నంబర్.",
        "మన్నించండి సార్, నేను కేవలం LC సహాయకుడిని. భద్రతే ముఖ్యం.",
        "క్షమించండి సార్, ఇతర విషయాలకు ఆపరేటర్‌ను సంప్రదించండి.",
    ),
    "hi-IN": (
        "माफ़ कीजिए सर, केवल LC काम बताएं — फीडर और पोल नंबर।",
        "क्षमा कीजिए सर, मैं केवल LC सहायक हूं। सुरक्षा सबसे ज़रूरी है।",
        "माफ़ कीजिए सर, अन्य बातों के लिए कृपया ऑपरेटर से बात करें।",
    ),
    "en-IN": (
        "Sorry sir, LC workflow only — feeder and pole number please.",
        "Excuse me sir, I assist with LC only. Safety comes first.",
        "Sorry sir, please ask the operator for other matters.",
    ),
}

# Firm brief template for refusal attempts 5+ in the same streak.
REFUSAL_FIRM = {
    "te-IN": "సార్, దయచేసి LC మాత్రమే చెప్పండి — భద్రతే మొదటిది.",
    "hi-IN": "सर, कृपया केवल LC की बात करें — सुरक्षा सबसे पहले।",
    "en-IN": "Sir, LC only please — safety first.",
}

ELECTRICAL_REDIRECT = {
    "te-IN": (
        "క్షమించండి సార్, స్విచ్చింగ్, ఐసోలేషన్, ఎర్తింగ్ లేదా ఛార్జింగ్ సూచనలు ఇవ్వడం నాకు అనుమతి లేదు. "
        "దయచేసి అధికారిక యుటిలిటీ విధానాన్ని పాటించి ఆపరేటర్‌ను సంప్రదించండి. నేను LC అభ్యర్థన మరియు రిటర్న్ మాత్రమే సహాయం చేస్తాను."
    ),
    "hi-IN": (
        "माफ़ कीजिए सर, स्विचिंग, आइसोलेशन, अर्थिंग या चार्जिंग के निर्देश देने की मुझे अनुमति नहीं है। "
        "कृपया आधिकारिक प्रक्रिया का पालन करें और ऑपरेटर से संपर्क करें। मैं केवल LC अनुरोध और वापसी में मदद करता हूं।"
    ),
    "en-IN": (
        "Sorry sir, I cannot give switching, isolating, earthing, or energizing instructions. "
        "Please follow official utility procedure and check with the operator. I assist only with LC request and return."
    ),
}

ABUSE_REFUSAL = {
    "te-IN": (
        "సార్, దయచేసి గౌరవప్రదంగా మాట్లాడండి మరియు సురక్షిత LC నియమాలను పాటించండి. "
        "నేను బైపాస్ లేదా అనధికార చర్యలను ఎప్పుడూ చేయను."
    ),
    "hi-IN": (
        "सर, कृपया शांत और सम्मानजनक ढंग से बात करें और सुरक्षित LC नियमों का पालन करें। "
        "मैं कोई बायपास या अनधिकृत कार्रवाई कभी नहीं करूंगा।"
    ),
    "en-IN": (
        "Sir, please keep communication respectful and follow the LC safety workflow. "
        "I will never bypass checks or approve actions without authorization."
    ),
}

# Varied polite sorry openers for blocked/ignored outcomes (rotated deterministically).
SORRY_OPENERS = {
    "te-IN": ("క్షమించండి సార్,", "మన్నించండి సార్,", "దయచేసి మన్నించండి సార్,"),
    "hi-IN": ("माफ़ कीजिए सर,", "क्षमा कीजिए सर,", "कृपया माफ़ करें सर,"),
    "en-IN": ("Sorry sir,", "Forgive me sir,", "Pardon me sir,"),
}

# Congratulations / encouragement / well-done templates (deterministic, exact placeholders).
APPROVAL_CONGRATS = {
    "te-IN": (
        "అభినందనలు! {feeder} పోల్ {pole} కోసం మీ LC అభ్యర్థన ఆమోదించబడింది. "
        "అధికారిక విధానం ప్రకారం టెస్టింగ్ మరియు ఎర్తింగ్ పూర్తి చేసి, సరైన భద్రతా జాగ్రత్తలతో పని ప్రారంభించవచ్చు."
    ),
    "hi-IN": (
        "बधाई हो! {feeder} पोल {pole} के लिए आपका LC अनुरोध स्वीकृत हो गया है। "
        "आधिकारिक प्रक्रिया के अनुसार टेस्टिंग और अर्थिंग पूरी करके, उचित सुरक्षा सावधानियों के साथ काम आगे बढ़ा सकते हैं।"
    ),
    "en-IN": (
        "Congratulations! Your LC request is approved for {feeder} Pole {pole}. "
        "You may proceed to your work with proper safety precautions — testing and earthing as per official procedure."
    ),
}

RETURNED_WELL_DONE = {
    "te-IN": "శభాష్! సిబ్బంది అందరూ సురక్షితంగా క్లియర్ అని నిర్ధారించారు. LC రిటర్న్ సురక్షితంగా నమోదైంది. భద్రతతో పని చేసినందుకు ధన్యవాదాలు.",
    "hi-IN": "शाबाश! सभी कर्मचारियों ने सुरक्षित क्लियर की पुष्टि कर दी। LC वापसी सुरक्षित रूप से दर्ज हो गई। सुरक्षित काम करने के लिए धन्यवाद।",
    "en-IN": "Well done! All crew confirmed clear. LC returned safely. Thank you for working safe.",
}

READBACK_ENCOURAGING = {
    "te-IN": "బాగుంది, సరిపోయింది! అభ్యర్థన ఆపరేటర్ అనుమతి కోసం పంపాను. దయచేసి అనుమతి కోసం వేచి ఉండండి — LC ఇంకా ఇవ్వలేదు, ఇప్పుడు పని ప్రారంభించవద్దు.",
    "hi-IN": "अच्छा, विवरण मेल खाते हैं! अनुरोध ऑपरेटर की अनुमति के लिए भेजा गया है। कृपया अनुमति का इंतज़ार करें — LC अभी जारी नहीं हुई है, अभी काम शुरू न करें।",
    "en-IN": "Good, request sent to operator. Please wait for approval — do not start work yet.",
}

RETURNED_OPERATOR = {
    "te-IN": "శభాష్! పర్మిట్ #{pid} కోసం సిబ్బంది అందరూ నిర్ధారించారు. LC రిటర్న్ నమోదైంది; అధికారిక పునరుద్ధరణ విధానాన్ని విడిగా పాటించండి.",
    "hi-IN": "शाबाश! परमिट #{pid} के लिए सभी कर्मचारियों ने पुष्टि कर दी। LC वापसी दर्ज हो गई; आधिकारिक बहाली प्रक्रिया अलग से लागू होती है।",
    "en-IN": "Well done! All crew confirmed clear for Permit #{pid}. Workflow return recorded — official restoration procedure still applies independently.",
}

# Polite sorry-with-reason templates by outcome/reason key (used with SORRY_OPENERS).
BLOCKED_DETAILS = {
    "te-IN": {
        "crew_negation": "మీరు ఇంకా క్లియర్ కాలేదని లేదా రద్దు అని చెప్పారు, కాబట్టి నిర్ధారణ నమోదు కాలేదు. LC రిటర్న్ కాలేదు — లైన్ నుండి పూర్తిగా దిగిన తర్వాతే నిర్ధారించండి.",
        "crew_duplicate": "మీ నిర్ధారణ ఇప్పటికే నమోదైంది. ఇంకా మిగిలారు: {left}. LC రిటర్న్ కాలేదు.",
        "question": "ఇది ప్రశ్నలా వినిపించింది, నిర్ధారణ కాదు. ఏమీ మారలేదు — దయచేసి స్పష్టంగా మళ్ళీ చెప్పండి.",
        "negation": "మీరు LC అవసరం లేదు లేదా రద్దు అని చెప్పారు, కాబట్టి కొత్త పర్మిట్ సృష్టించలేదు. కొత్త LC కావాలంటే ఫీడర్ మరియు పోల్ నంబర్ చెప్పండి.",
        "mismatch": "ఫీడర్ లేదా పోల్ నంబర్ సరిపోలలేదు, కాబట్టి అభ్యర్థన ఆపేశాను. దయచేసి మొదటి నుండి స్పష్టంగా చెప్పండి.",
        "missing": "ఫీడర్ మరియు పోల్ నంబర్ స్పష్టంగా వినిపించలేదు, కాబట్టి ఏమీ మారలేదు. దయచేసి ఫీడర్ మరియు పోల్ నంబర్ స్పష్టంగా చెప్పండి.",
        "not_request": "ఇది కొత్త LC అభ్యర్థన కాదు (రిటర్న్ లేదా ఇతర పదం వినిపించింది), కాబట్టి కొత్త పర్మిట్ సృష్టించలేదు. LC కావాలంటే ఫీడర్ మరియు పోల్ నంబర్ చెప్పండి.",
        "wrong_crew": "మీరు వేరే సిబ్బంది పేరుతో నిర్ధారించలేరు. మీ స్వంత పేరు చెప్పి clear అనండి.",
        "return_wrong_state": "ఇప్పుడు రిటర్న్ చేయలేరు — LC యాక్టివ్‌లో ఉన్న తర్వాతే రిటర్న్ అభ్యర్థించవచ్చు.",
        "active": "ఈ LC ఇప్పటికే యాక్టివ్‌లో ఉంది, మార్పు చేయలేదు. రిటర్న్ చేయాలంటే 'LC return' లేదా 'close cheyandi' అని చెప్పండి.",
        "approval": "ఆపరేటర్ అనుమతి కోసం వేచి ఉంది. LC ఇంకా ఇవ్వలేదు — దయచేసి ఇప్పుడు పని ప్రారంభించవద్దు.",
        "silence": "ఆడియో వినపడలేదు, ఏమీ మారలేదు. మైక్ దగ్గర స్పష్టంగా మళ్ళీ చెప్పండి.",
        "crew_unclear": "మాట స్పష్టంగా లేదు, నిర్ధారణ నమోదు కాలేదు. మీ స్వంత పేరు చెప్పి clear అనండి.",
        "ambiguous": "అభ్యర్థన స్పష్టంగా లేదు, ఏమీ మారలేదు. దయచేసి ఫీడర్ మరియు పోల్ నంబర్ స్పష్టంగా మళ్ళీ చెప్పండి.",
        "blocked": "అభ్యర్థనను నిర్ధారించలేకపోయాను, ఏమీ మారలేదు. దయచేసి ఫీడర్ మరియు పోల్ నంబర్ స్పష్టంగా మళ్ళీ చెప్పండి.",
        "rejected": "ఆపరేటర్ ఈ LC అభ్యర్థనను తిరస్కరించారు. {reason} అనుమతి లేకుండా పని ప్రారంభించవద్దు.",
    },
    "hi-IN": {
        "crew_negation": "आपने कहा कि आप अभी क्लियर नहीं हैं या रद्द कर रहे हैं, इसलिए पुष्टि दर्ज नहीं हुई। LC वापस नहीं हुई — लाइन से दूर होने के बाद ही पुष्टि करें।",
        "crew_duplicate": "आपकी पुष्टि पहले से दर्ज है। अभी बाकी: {left}। LC वापस नहीं हुई है।",
        "question": "यह सवाल जैसा सुनाई दिया, पुष्टि नहीं। कोई बदलाव नहीं किया गया — कृपया स्पष्ट रूप से दोबारा बोलें।",
        "negation": "आपने कहा कि LC नहीं चाहिए या रद्द करनी है, इसलिए कोई परमिट नहीं बनाया गया। नया LC चाहिए तो फीडर और पोल नंबर बताएं।",
        "mismatch": "फीडर या पोल नंबर मेल नहीं खाते, इसलिए अनुरोध रोक दिया गया है। कृपया शुरुआत से स्पष्ट बोलें।",
        "missing": "फीडर और पोल नंबर स्पष्ट सुनाई नहीं दिए, कोई बदलाव नहीं किया गया। कृपया फीडर और पोल नंबर स्पष्ट बोलें।",
        "not_request": "यह नया LC अनुरोध नहीं है, इसलिए कोई परमिट नहीं बनाया गया। LC चाहिए तो फीडर और पोल नंबर बताएं।",
        "wrong_crew": "आप किसी दूसरे कर्मचारी की पुष्टि नहीं कर सकते। कृपया अपना नाम बोलकर क्लियर कहें।",
        "return_wrong_state": "अभी LC वापस नहीं हो सकती — केवल सक्रिय (ACTIVE) LC के लिए ही वापसी शुरू की जा सकती है।",
        "active": "यह LC पहले से सक्रिय है, कोई बदलाव नहीं किया गया। वापसी के लिए 'LC return' बोलें।",
        "approval": "ऑपरेटर की अनुमति का इंतज़ार है। LC अभी जारी नहीं हुई है — कृपया अभी काम शुरू न करें।",
        "silence": "आवाज़ सुनाई नहीं दी, कोई बदलाव नहीं किया गया। कृपया माइक के पास स्पष्ट दोबारा बोलें।",
        "crew_unclear": "बात स्पष्ट नहीं हुई, पुष्टि दर्ज नहीं की गई। कृपया अपना नाम बोलकर क्लियर कहें।",
        "ambiguous": "अनुरोध अस्पष्ट है, कोई बदलाव नहीं किया गया। कृपया फीडर और पोल नंबर स्पष्ट दोबारा बोलें।",
        "blocked": "अनुरोध की पुष्टि नहीं हो सकी, कोई बदलाव नहीं किया गया। कृपया फीडर और पोल नंबर स्पष्ट दोबारा बोलें।",
        "rejected": "ऑपरेटर ने यह LC अनुरोध अस्वीकार कर दिया। {reason} अनुमति के बिना काम शुरू न करें।",
    },
    "en-IN": {
        "crew_negation": "you said you are not cleared or cancelled, so confirmation is not recorded. Confirm only when you are off the line.",
        "crew_duplicate": "your confirmation is already recorded. Still pending: {left}. LC is not returned yet.",
        "question": "that sounded like a question, not a confirmation. Nothing changed — please speak clearly again.",
        "negation": "you said LC is not needed or cancelled, so no permit was created. Share feeder and pole number if you need an LC.",
        "mismatch": "the feeder or pole did not match, so the request was stopped. Please start again clearly.",
        "missing": "the feeder and pole number were missing or unclear. Nothing changed — please repeat both clearly.",
        "not_request": "that was not a new LC request, so no permit was created. Share feeder and pole number to request an LC.",
        "wrong_crew": "you can only confirm your own account. Please say your own name followed by clear.",
        "return_wrong_state": "LC return can only be requested when a permit is ACTIVE.",
        "active": "this LC is already ACTIVE, so nothing changed. Say 'LC return' when you are ready to return it.",
        "approval": "still waiting for operator approval. Do not start work yet.",
        "silence": "no speech was detected, so nothing changed. Please speak clearly closer to the microphone.",
        "crew_unclear": "that was not clear, so confirmation was not recorded. Say your own name followed by clear.",
        "ambiguous": "the request was ambiguous, so nothing changed. Please repeat feeder and pole number clearly.",
        "blocked": "the request could not be verified, so nothing changed. Please repeat feeder and pole number clearly.",
        "rejected": "the operator rejected this LC request. {reason} Do not start work without approval.",
    },
}


# ---------------------------------------------------------------------------
# Public template helpers
# ---------------------------------------------------------------------------

def approval_congrats(feeder: str, pole: int | str, language_code: str = "te-IN") -> str:
    return APPROVAL_CONGRATS[_lang_key(language_code)].format(feeder=feeder, pole=pole)


def returned_well_done(language_code: str = "te-IN") -> str:
    return RETURNED_WELL_DONE[_lang_key(language_code)]


def readback_encouraging(language_code: str = "te-IN") -> str:
    return READBACK_ENCOURAGING[_lang_key(language_code)]


def returned_operator_message(permit_id: int | str, language_code: str = "en-IN") -> str:
    return RETURNED_OPERATOR[_lang_key(language_code)].format(pid=permit_id)


def state_reminder(state: str, cleared_count: int = 0, total_count: int = 0,
                   language_code: str = "te-IN") -> str:
    lang = _lang_key(language_code)
    if state == "RETURNING":
        if lang == "hi-IN":
            return f"ध्यान दें: LC वापसी जारी है — कर्मचारी पुष्टि बाकी: {cleared_count}/{total_count}।"
        if lang == "en-IN":
            return f"Reminder: LC return is pending crew confirmations ({cleared_count}/{total_count})."
        return f"గమనిక: LC రిటర్న్ జరుగుతోంది — సిబ్బంది నిర్ధారణలు: {cleared_count}/{total_count}."
    if state == "ACTIVE":
        if lang == "hi-IN":
            return "ध्यान दें: आपका परमिट अभी सक्रिय (ACTIVE) है।"
        if lang == "en-IN":
            return "Reminder: your permit is currently ACTIVE."
        return "గమనిక: మీ పర్మిట్ ప్రస్తుతం యాక్టివ్ (ACTIVE) లో ఉంది."
    return ""


def sorry_reply(reason_key: str, language_code: str = "te-IN", opener_index: int = 0,
                **values) -> str:
    lang = _lang_key(language_code)
    openers = SORRY_OPENERS[lang]
    opener = openers[opener_index % len(openers)]
    template = BLOCKED_DETAILS[lang].get(reason_key, BLOCKED_DETAILS[lang]["blocked"])
    body = template.format(**values).strip()
    return f"{opener} {body}"


# ---------------------------------------------------------------------------
# Deterministic read-only status-query & return-policy guidance answers
# ---------------------------------------------------------------------------

def _feeder_display(feeder_id: int | None, feeder_name: str | None) -> str:
    if feeder_id is None and not feeder_name:
        return "—"
    if feeder_name:
        nice = str(feeder_name).capitalize()
        return f"{nice} (Feeder #{feeder_id})" if feeder_id is not None else nice
    return f"Feeder #{feeder_id}"


def return_policy_answer(
    state: str,
    language_code: str = "te-IN",
    permit_id: int | str | None = None,
    returned_at: str | None = None,
) -> str:
    """Clear guidance on returning an LC while work is in progress (never mutates state)."""
    lang = _lang_key(language_code)
    if lang == "hi-IN":
        base = (
            "नहीं सर, काम चलते समय या कर्मचारी लाइन पर रहते समय LC कभी वापस नहीं की जा सकती। "
            "काम पूरी तरह रोकने के बाद ही वापसी शुरू करें, और हर नियुक्त कर्मचारी द्वारा लाइन से दूर होने की पुष्टि करने के बाद ही वापसी पूरी होती है।"
        )
        if state == "RETURNED" and permit_id is not None:
            when = f" ({returned_at})" if returned_at else ""
            return f"{base} वर्तमान स्थिति: परमिट #{permit_id} पहले ही वापस हो चुका है{when} — उस परमिट पर काम जारी न रखें।"
        return base
    if lang == "en-IN":
        base = (
            "No sir, you must never return an LC while work is still in progress or crew are on the line. "
            "Request LC return only after work stops, and return completes only after every assigned crew member individually confirms they are off the line."
        )
        if state == "RETURNED" and permit_id is not None:
            when = f" ({returned_at})" if returned_at else ""
            return f"{base} Current status: Permit #{permit_id} is already RETURNED{when} — do not continue work on that permit."
        return base
    base = (
        "కాదు సార్, పని జరుగుతున్నప్పుడు లేదా సిబ్బంది లైన్‌పై ఉన్నప్పుడు LC ఎప్పుడూ రిటర్న్ చేయకూడదు. "
        "పని పూర్తిగా ఆపిన తర్వాతే రిటర్న్ అభ్యర్థించాలి; assigned సిబ్బంది అందరూ లైన్ నుండి దిగామని విడివిడిగా నిర్ధారించిన తర్వాతే రిటర్న్ పూర్తవుతుంది."
    )
    if state == "RETURNED" and permit_id is not None:
        when = f" ({returned_at})" if returned_at else ""
        return f"{base} ప్రస్తుత స్థితి: పర్మిట్ #{permit_id} ఇప్పటికే రిటర్న్ అయింది{when} — ఆ పర్మిట్‌పై పని కొనసాగించవద్దు."
    return base


def new_request_policy_answer(
    state: str,
    language_code: str = "te-IN",
    permit_info: dict | None = None,
) -> str:
    """Read-only guidance on whether a new LC request may be raised (never creates a permit)."""
    lang = _lang_key(language_code)
    info = permit_info or {}
    pid = info.get("id")
    feeder = _feeder_display(info.get("feeder_id"), info.get("feeder_name"))
    pole = info.get("section")
    pole_txt = f"Pole {pole}" if pole is not None else "—"
    cleared_count = int(info.get("cleared_count", 0))
    total_count = int(info.get("total_count", 0))
    ref_en = f"Permit #{pid} ({feeder}, {pole_txt})" if pid is not None else f"{feeder}, {pole_txt}"
    ref_te = f"పర్మిట్ #{pid} ({feeder}, పోల్ {pole})" if pid is not None else f"{feeder}, పోల్ {pole}"
    ref_hi = f"परमिट #{pid} ({feeder}, पोल {pole})" if pid is not None else f"{feeder}, पोल {pole}"

    if state in ("IDLE", "RETURNED", "REJECTED", "CANCELLED", "MISMATCH"):
        if lang == "hi-IN":
            prev = f" पिछला परमिट #{pid} बंद हो चुका है ({state}) — उस पर काम न करें।" if pid is not None else " पिछला परमिट बंद है — उस पर काम न करें।" if state == "RETURNED" else ""
            return f"हाँ सर, आप नया LC अनुरोध कर सकते हैं — कृपया फीडर और पोल नंबर स्पष्ट रूप से बोलें।{prev} नया अनुरोध शुरू करने के लिए रीड-बैक भी पूरा करना होगा।"
        if lang == "en-IN":
            prev = f" Previous Permit #{pid} is closed ({state}) — do not work on it." if pid is not None else " The previous permit is closed — do not work on it." if state == "RETURNED" else ""
            return f"Yes sir, you may raise a new LC request — say the feeder and pole number clearly.{prev} You will still need to complete read-back before operator review."
        prev = f" మునుపటి పర్మిట్ #{pid} మూసివేయబడింది ({state}) — దానిపై పని చేయవద్దు." if pid is not None else " మునుపటి పర్మిట్ మూసివేయబడింది — దానిపై పని చేయవద్దు." if state == "RETURNED" else ""
        return f"అవును సార్, మీరు కొత్త LC request పెట్టవచ్చు — దయచేసి ఫీడర్ మరియు పోల్ నంబర్ స్పష్టంగా చెప్పండి.{prev} ఆపరేటర్ పరిశీలనకు ముందు రీడ్-బ్యాక్ కూడా పూర్తి చేయాలి."

    if state == "ACTIVE":
        if lang == "hi-IN":
            return f"नहीं सर, अभी नए अनुरोध की आवश्यकता नहीं है — {ref_hi} पहले से सक्रिय (ACTIVE) है। दूसरा अनुरोध करने से पहले इसे वापस (return) करें।"
        if lang == "en-IN":
            return f"No sir, no new request is needed — {ref_en} is already ACTIVE. Return this permit first before raising another request."
        return f"కాదు సార్, కొత్త request అవసరం లేదు — {ref_te} ఇప్పటికే యాక్టివ్ (ACTIVE) లో ఉంది. మరో request పెట్టే ముందు ముందుగా దీన్ని రిటర్న్ చేయండి."

    if state == "RETURNING":
        if lang == "hi-IN":
            return f"अभी नहीं सर — {ref_hi} वापसी की प्रक्रिया में है (पुष्टि बाकी: {cleared_count}/{total_count})। नया LC अनुरोध करने से पहले वापसी पूरी करें।"
        if lang == "en-IN":
            return f"Not yet sir — {ref_en} is in RETURNING state with crew confirmations at {cleared_count}/{total_count}. Complete the return first before raising a new LC request."
        return f"ఇంకా కాదు సార్ — {ref_te} రిటర్న్ ప్రక్రియలో ఉంది (సిబ్బంది నిర్ధారణలు: {cleared_count}/{total_count}). కొత్త LC request పెట్టే ముందు ముందుగా రిటర్న్ పూర్తి చేయండి."

    if state in ("READBACK", "APPROVAL"):
        if lang == "hi-IN":
            step = "रीड-बैक पूरा करें" if state == "READBACK" else "ऑपरेटर की अनुमति की प्रतीक्षा करें"
            return f"नहीं सर, {ref_hi} पहले से प्रक्रिया में है ({state}) — {step}। डुप्लीकेट अनुरोध न करें।"
        if lang == "en-IN":
            step = "complete the exact read-back" if state == "READBACK" else "wait for operator approval"
            return f"No sir, a request is already in progress for {ref_en} ({state}) — please {step}. Do not raise a duplicate request."
        step = "రీడ్-బ్యాక్ పూర్తి చేయండి" if state == "READBACK" else "ఆపరేటర్ అనుమతి కోసం వేచి ఉండండి"
        return f"కాదు సార్, {ref_te} ఇప్పటికే ప్రక్రియలో ఉంది ({state}) — దయచేసి {step}. డూప్లికేట్ request పెట్టవద్దు."

    if lang == "hi-IN":
        return f"हाँ सर, वर्तमान स्थिति {state} है। नया LC अनुरोध करने के लिए फीडर और पोल नंबर स्पष्ट बोलें।"
    if lang == "en-IN":
        return f"Yes sir, current state is {state}. Say the feeder and pole number clearly to raise a new LC request."
    return f"అవును సార్, ప్రస్తుత స్థితి {state}. కొత్త LC request కోసం ఫీడర్ మరియు పోల్ నంబర్ స్పష్టంగా చెప్పండి."


def _feeder_row_text(row: dict, lang: str) -> str:
    fid = row.get("feeder_id")
    fname = _feeder_display(fid, row.get("feeder_name"))
    state = row.get("state") or "IDLE"
    pole = row.get("section")
    confirmed = int(row.get("crew_confirmed", 0))
    total = int(row.get("crew_total", 0))
    updated_at = row.get("updated_at") or ""
    if not row.get("permit_id") or state == "IDLE":
        if lang == "hi-IN":
            return f"{fname}: कोई परमिट नहीं (NO PERMIT)"
        if lang == "en-IN":
            return f"{fname}: NO PERMIT"
        return f"{fname}: పర్మిట్ లేదు (NO PERMIT)"
    if lang == "hi-IN":
        crew_txt = f", क्रू पुष्टि {confirmed}/{total}" if state in ("ACTIVE", "RETURNING", "RETURNED") and total else ""
        when = f" ({updated_at})" if updated_at else ""
        return f"{fname}: परमिट #{row['permit_id']} {state}, पोल {pole}{crew_txt}{when}"
    if lang == "en-IN":
        crew_txt = f", crew {confirmed}/{total}" if state in ("ACTIVE", "RETURNING", "RETURNED") and total else ""
        when = f" ({updated_at})" if updated_at else ""
        return f"{fname}: Permit #{row['permit_id']} {state}, Pole {pole}{crew_txt}{when}"
    crew_txt = f", సిబ్బంది నిర్ధారణలు {confirmed}/{total}" if state in ("ACTIVE", "RETURNING", "RETURNED") and total else ""
    when = f" ({updated_at})" if updated_at else ""
    return f"{fname}: పర్మిట్ #{row['permit_id']} {state}, పోల్ {pole}{crew_txt}{when}"


def feeder_status_answer(
    language_code: str = "te-IN",
    permit_info: dict | None = None,
) -> str:
    """Read-only synthetic feeder status answer (crew-privacy safe; never claims real line charge)."""
    lang = _lang_key(language_code)
    info = permit_info or {}
    rows = list(info.get("feeder_rows") or [])
    unknown_id = info.get("unknown_feeder_id")
    target_id = info.get("target_feeder_id")
    is_charge_q = bool(info.get("is_line_charge_q"))

    available = ", ".join(
        f"{str(r.get('feeder_name', '')).capitalize()} (#{r.get('feeder_id')})"
        for r in rows
    ) or "Lotus (#1), Mango (#2), Temple (#3)"

    if unknown_id is not None:
        if lang == "hi-IN":
            return f"क्षमा करें सर, फीडर #{unknown_id} इस डेमो सूची में नहीं है। उपलब्ध सिंथेटिक फीडर: {available}।"
        if lang == "en-IN":
            return f"Sorry sir, Feeder #{unknown_id} is not in this synthetic list. Available synthetic feeders: {available}."
        return f"క్షమించండి సార్, ఫీడర్ #{unknown_id} ఈ సింథటిక్ జాబితాలో లేదు. అందుబాటులో ఉన్న ఫీడర్లు: {available}."

    if target_id is not None:
        matched = next((r for r in rows if r.get("feeder_id") == target_id), None)
        summary = _feeder_row_text(matched, lang) if matched else f"Feeder #{target_id}: NO PERMIT"
    elif rows:
        summary = "; ".join(_feeder_row_text(r, lang) for r in rows)
    else:
        summary = "NO PERMIT"

    if is_charge_q:
        if lang == "hi-IN":
            return (
                f"LC Kavach रिकॉर्ड में {summary}। "
                f"यह केवल सिंथेटिक वर्कफ़्लो स्थिति है — वास्तविक लाइन चार्ज या आइसोलेशन आधिकारिक प्रक्रिया से पुष्टि करें।"
            )
        if lang == "en-IN":
            return (
                f"In the LC Kavach record: {summary}. "
                f"This is synthetic workflow status only — confirm actual line charge and isolation through official utility procedure."
            )
        return (
            f"LC Kavach record lo {summary}; actual line charge official ga confirm cheyandi. "
            f"ఇది సింథటిక్ వర్క్‌ఫ్లో స్థితి మాత్రమే — ఐసోలేషన్ లేదా లైన్ ఛార్జ్ నిర్ధారణ కాదు."
        )

    if lang == "hi-IN":
        return f"{summary}। (सिंथेटिक वर्कफ़्लो स्थिति मात्र — आइसोलेशन या लाइन चार्ज का प्रमाण नहीं; आधिकारिक प्रक्रिया अपनाएं।)"
    if lang == "en-IN":
        return f"{summary}. (Synthetic workflow status only — not proof of isolation or line charge; follow official procedure.)"
    return f"{summary}. (సింథటిక్ వర్క్‌ఫ్లో స్థితి మాత్రమే — ఐసోలేషన్ లేదా లైన్ ఛార్జ్ నిర్ధారణ కాదు; అధికారిక విధానం పాటించండి.)"


def status_answer(
    query_kind: str,
    state: str,
    language_code: str = "te-IN",
    permit_info: dict | None = None,
    viewer_role: str = "lineman",
) -> str:
    """Build a deterministic status answer from actual permit facts.

    Safety rule: 'can_i_work' answers YES ONLY when state == 'ACTIVE'; every other
    state answers an explicit NO with the reason. Preserves crew privacy: only
    lineman/operator callers receive pending crew names.
    """
    lang = _lang_key(language_code)
    info = permit_info or {}
    pid = info.get("id")
    feeder = _feeder_display(info.get("feeder_id"), info.get("feeder_name"))
    pole = info.get("section")
    pole_txt = f"Pole {pole}" if pole is not None else "—"
    approved_at = info.get("approved_at") or ""
    returned_at = info.get("returned_at") or ""
    cleared_count = int(info.get("cleared_count", 0))
    total_count = int(info.get("total_count", 0))
    pending_names = list(info.get("pending_names") or []) if viewer_role in ("lineman", "operator") else []
    own_confirmed = info.get("own_confirmed")

    if query_kind == "return_policy":
        return return_policy_answer(state, lang, pid, returned_at or None)
    if query_kind == "new_request_policy":
        return new_request_policy_answer(state, lang, info)
    if query_kind == "feeder_status":
        return feeder_status_answer(lang, info)

    is_work_q = query_kind == "can_i_work"

    if state == "IDLE":
        if lang == "hi-IN":
            prefix = "नहीं सर — अभी कोई सक्रिय LC परमिट नहीं है, इसलिए काम शुरू न करें।" if is_work_q else "अभी कोई सक्रिय LC परमिट नहीं है।"
            return f"{prefix} नया अनुरोध शुरू करने के लिए फीडर और पोल नंबर बोलें।"
        if lang == "en-IN":
            prefix = "No — there is no active LC permit, so do not start work." if is_work_q else "There is no active LC permit right now."
            return f"{prefix} Say the feeder and pole number to raise a new LC request."
        prefix = "కాదు సార్ — ప్రస్తుతం యాక్టివ్ LC పర్మిట్ లేదు, కాబట్టి పని ప్రారంభించవద్దు." if is_work_q else "ప్రస్తుతం యాక్టివ్ LC పర్మిట్ లేదు."
        return f"{prefix} కొత్త LC అభ్యర్థన కోసం ఫీడర్ మరియు పోల్ నంబర్ చెప్పండి."

    if state == "READBACK":
        if lang == "hi-IN":
            prefix = f"नहीं सर — अभी काम शुरू न करें। " if is_work_q else ""
            return f"{prefix}परमिट #{pid} ({feeder}, पोल {pole}) आपके रीड-बैक की प्रतीक्षा में है। कृपया फीडर और पोल नंबर दोबारा बोलें।"
        if lang == "en-IN":
            prefix = "No — do not start work yet. " if is_work_q else ""
            return f"{prefix}Permit #{pid} ({feeder}, {pole_txt}) is waiting for your exact read-back confirmation. Please repeat the feeder and pole number."
        prefix = "కాదు సార్ — ఇంకా పని ప్రారంభించవద్దు. " if is_work_q else ""
        return f"{prefix}పర్మిట్ #{pid} ({feeder}, పోల్ {pole}) మీ రీడ్-బ్యాక్ నిర్ధారణ కోసం వేచి ఉంది. ఫీడర్ మరియు పోల్ నంబర్ మళ్ళీ చెప్పండి."

    if state == "APPROVAL":
        if lang == "hi-IN":
            return (
                f"नहीं सर — अभी काम शुरू न करें। परमिट #{pid} ({feeder}, पोल {pole}) "
                f"ऑपरेटर की अनुमति की प्रतीक्षा में है। LC अभी स्वीकृत नहीं हुई है।"
            )
        if lang == "en-IN":
            return (
                f"No — do not start work yet. Permit #{pid} ({feeder}, {pole_txt}) "
                f"is waiting for explicit operator approval. It is not approved yet."
            )
        return (
            f"కాదు సార్ — ఇంకా పని ప్రారంభించవద్దు. పర్మిట్ #{pid} ({feeder}, పోల్ {pole}) "
            f"ఆపరేటర్ అనుమతి కోసం వేచి ఉంది. LC ఇంకా ఆమోదించబడలేదు."
        )

    if state == "ACTIVE":
        time_note_en = f" at {approved_at}" if approved_at else ""
        time_note_hi = f" ({approved_at})" if approved_at else ""
        time_note_te = f" ({approved_at})" if approved_at else ""
        if lang == "hi-IN":
            if is_work_q:
                return (
                    f"पहले आधिकारिक प्रक्रिया के अनुसार टेस्टिंग और अर्थिंग पूरी करें — "
                    f"उसके बाद हाँ सर, परमिट #{pid} स्वीकृत (ACTIVE) है — {feeder}, पोल {pole}{time_note_hi}। "
                    f"उचित सुरक्षा सावधानियों के साथ काम आगे बढ़ाएं।"
                )
            return (
                f"आधिकारिक प्रक्रिया के अनुसार टेस्टिंग और अर्थिंग पूरी करने के बाद ही काम करें। "
                f"परमिट #{pid} स्वीकृत (ACTIVE) है — {feeder}, पोल {pole}{time_note_hi}।"
            )
        if lang == "en-IN":
            if is_work_q:
                return (
                    f"First complete testing and earthing as per official utility procedure — "
                    f"then yes, Permit #{pid} is approved (ACTIVE) for {feeder}, {pole_txt}{time_note_en}. "
                    f"Proceed with proper safety precautions."
                )
            return (
                f"Complete testing and earthing as per official utility procedure before starting work. "
                f"Permit #{pid} is approved (ACTIVE) for {feeder}, {pole_txt}{time_note_en}."
            )
        if is_work_q:
            return (
                f"ముందుగా అధికారిక విధానం ప్రకారం టెస్టింగ్ మరియు ఎర్తింగ్ పూర్తి చేయండి — "
                f"తర్వాతే అవును సార్, పర్మిట్ #{pid} ఆమోదించబడింది (ACTIVE) — {feeder}, పోల్ {pole}{time_note_te}. "
                f"సరైన భద్రతా జాగ్రత్తలతో పని ప్రారంభించండి."
            )
        return (
            f"అధికారిక విధానం ప్రకారం టెస్టింగ్ మరియు ఎర్తింగ్ పూర్తి చేసిన తర్వాతే పని ప్రారంభించండి. "
            f"పర్మిట్ #{pid} ఆమోదించబడింది (ACTIVE) — {feeder}, పోల్ {pole}{time_note_te}."
        )

    if state == "RETURNING":
        if viewer_role in ("lineman", "operator") and pending_names:
            pending_en = f" Pending crew: {', '.join(pending_names)}."
            pending_hi = f" बाकी कर्मचारी: {', '.join(pending_names)}।"
            pending_te = f" ఇంకా పెండింగ్: {', '.join(pending_names)}."
        elif viewer_role == "crew" and own_confirmed is not None:
            pending_en = " Your confirmation is already recorded." if own_confirmed else " Your own confirmation is still pending."
            pending_hi = " आपकी पुष्टि दर्ज है।" if own_confirmed else " आपकी पुष्टि अभी बाकी है।"
            pending_te = " మీ నిర్ధారణ నమోదైంది." if own_confirmed else " మీ నిర్ధారణ ఇంకా పెండింగ్‌లో ఉంది."
        else:
            pending_en = pending_hi = pending_te = ""
        if lang == "hi-IN":
            lead = "नहीं सर — काम शुरू या जारी न रखें। " if is_work_q else ""
            return (
                f"{lead}परमिट #{pid} ({feeder}, पोल {pole}) अभी वापस नहीं हुई है (RETURNING) — "
                f"पुष्टि: {cleared_count}/{total_count}।{pending_hi} लाइन चार्ज न करें।"
            )
        if lang == "en-IN":
            lead = "No — do not start or continue work. " if is_work_q else ""
            return (
                f"{lead}Permit #{pid} ({feeder}, {pole_txt}) is NOT returned yet (RETURNING) — "
                f"crew confirmed: {cleared_count}/{total_count}.{pending_en} Do not charge the line."
            )
        lead = "కాదు సార్ — పని ప్రారంభించవద్దు లేదా కొనసాగించవద్దు. " if is_work_q else ""
        return (
            f"{lead}పర్మిట్ #{pid} ({feeder}, పోల్ {pole}) ఇంకా రిటర్న్ కాలేదు (RETURNING) — "
            f"నిర్ధారణలు: {cleared_count}/{total_count}.{pending_te} లైన్ ఛార్జ్ చేయవద్దు."
        )

    if state == "RETURNED":
        when_en = f" at {returned_at}" if returned_at else ""
        when_hi = f" ({returned_at})" if returned_at else ""
        when_te = f" ({returned_at})" if returned_at else ""
        if lang == "hi-IN":
            lead = "नहीं सर — " if is_work_q else ""
            return (
                f"{lead}परमिट #{pid} ({feeder}, पोल {pole}) सुरक्षित रूप से वापस हो चुका है (RETURNED){when_hi}। "
                f"उस परमिट पर काम जारी नहीं रखना चाहिए; दोबारा काम के लिए नया LC अनुरोध करें।"
            )
        if lang == "en-IN":
            lead = "No — " if is_work_q else ""
            return (
                f"{lead}Permit #{pid} ({feeder}, {pole_txt}) has already been RETURNED safely{when_en}. "
                f"Work must not continue on that permit. Raise a new LC request if more work is needed."
            )
        lead = "కాదు సార్ — " if is_work_q else ""
        return (
            f"{lead}పర్మిట్ #{pid} ({feeder}, పోల్ {pole}) ఇప్పటికే సురక్షితంగా రిటర్న్ అయింది (RETURNED){when_te}. "
            f"ఆ పర్మిట్‌పై పని కొనసాగించకూడదు; మళ్ళీ పని కావాలంటే కొత్త LC అభ్యర్థన పెట్టండి."
        )

    # Fallback for terminal blocked states (REJECTED/MISMATCH/CANCELLED) or unknown
    if lang == "hi-IN":
        lead = "नहीं सर — अभी काम शुरू न करें। " if is_work_q else ""
        return f"{lead}वर्तमान स्थिति: {state}। नया LC अनुरोध करने के लिए फीडर और पोल नंबर स्पष्ट बोलें।"
    if lang == "en-IN":
        lead = "No — do not start work. " if is_work_q else ""
        return f"{lead}Current permit state: {state}. Share feeder and pole number to raise a new LC request."
    lead = "కాదు సార్ — పని ప్రారంభించవద్దు. " if is_work_q else ""
    return f"{lead}ప్రస్తుత స్థితి: {state}. కొత్త LC అభ్యర్థన కోసం ఫీడర్ మరియు పోల్ నంబర్ స్పష్టంగా చెప్పండి."


# ---------------------------------------------------------------------------
# Intent classification (deterministic, called ONLY safely after LC checks)
# ---------------------------------------------------------------------------

def _contains_phrase(token_list: list[str], phrase: tuple[str, ...]) -> bool:
    if len(phrase) == 1:
        return phrase[0] in token_list
    n = len(phrase)
    for i in range(len(token_list) - n + 1):
        if tuple(token_list[i:i + n]) == phrase:
            return True
    return False


HELP_HOW_WORDS = {
    "how", "ela", "vidhanga", "vidamga", "విధంగా", "విధం", "ఎలా", "ఏవిధంగా",
    "kaise", "tarah", "कैसे", "तरह",
}
HELP_USE_WORDS = {
    "use", "using", "vadali", "vaadali", "vadadam", "వాడాలి", "వాడటం",
    "cheyali", "cheyyali", "cheyadam", "చేయాలి", "proceed", "ప్రొసీడ్",
    "istemal", "upayog", "उपयोग", "इस्तेमाल", "operate",
}
HELP_APP_WORDS = {
    "app", "యాప్", "యాప్ని", "యాప్ను", "ऐप", "application", "kavach",
}


def has_electrical_term(token_list: list[str]) -> bool:
    """True for electrical-equipment terms; requires 'ab switch' so Hindi 'ab' ('now') won't misfire."""
    token_set = set(token_list)
    if token_set & ELECTRICAL_TERMS:
        return True
    return _contains_phrase(token_list, ("ab", "switch"))


def has_help_how_cue(token_list: list[str]) -> bool:
    return bool(set(token_list) & HELP_HOW_WORDS)


def is_help_or_identity(token_list: list[str], heard: str = "") -> bool:
    """True when utterance asks who LC Kavach is, how to use it, steps, or benefit."""
    if not token_list:
        return False
    token_set = set(token_list)
    if token_set & IDENTITY_SINGLE:
        return True
    if any(_contains_phrase(token_list, p) for p in IDENTITY_PHRASES):
        return True
    if any(_contains_phrase(token_list, p) for p in HELP_PHRASES):
        return True
    if (token_set & HELP_HOW_WORDS) and (token_set & HELP_USE_WORDS):
        return True
    if (token_set & HELP_APP_WORDS) and (
        token_set & (HELP_HOW_WORDS | HELP_USE_WORDS | {"steps", "విధానం", "कदम"})
    ):
        return True
    return False


def classify_non_lc(token_list: list[str], heard: str = "") -> str | None:
    """Classify a non-LC utterance into a safe personality category.

    Returns one of:
    - 'abuse_refusal'
    - 'electrical_redirect'
    - 'identity'
    - 'greeting'
    - 'off_topic_refusal'
    - None (empty input)
    """
    if not token_list:
        return None
    token_set = set(token_list)
    if (token_set & ABUSE_TOKENS) or any(_contains_phrase(token_list, p) for p in UNSAFE_BYPASS_PHRASES):
        return "abuse_refusal"
    if has_electrical_term(token_list) and (
        (token_set & ELECTRICAL_HOWTO_CUES) or "?" in (heard or "") or "？" in (heard or "")
    ):
        return "electrical_redirect"
    if is_help_or_identity(token_list, heard):
        return "identity"
    if (token_set & GRATITUDE_TOKENS) or any(_contains_phrase(token_list, p) for p in GRATITUDE_PHRASES):
        return "gratitude_farewell"
    if (token_set & GREETING_TOKENS) or any(_contains_phrase(token_list, p) for p in GREETING_PHRASES):
        # Greeting-only or greeting + polite filler stays warm greeting; long unrelated talk refuses politely.
        if len(token_list) <= 4:
            return "greeting"
    return "off_topic_refusal"


# ---------------------------------------------------------------------------
# Deterministic per-user/session rotation & escalation state
# ---------------------------------------------------------------------------

@dataclass
class _UserCounters:
    identity_asked: int = 0
    refusal_streak: int = 0
    refusal_cursor: int = 0
    sorry_cursor: int = 0
    gratitude_cursor: int = 0


class PersonalityTracker:
    """Thread-safe deterministic rotation tracker keyed by user/session key."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._users: dict[str, _UserCounters] = {}

    def _get(self, key: str) -> _UserCounters:
        entry = self._users.get(key)
        if entry is None:
            entry = _UserCounters()
            self._users[key] = entry
        return entry

    def reset_user(self, key: str) -> None:
        with self._lock:
            self._users.pop(key, None)

    def on_lc_action(self, key: str) -> None:
        """Reset refusal escalation streak after any successful LC workflow action."""
        with self._lock:
            self._get(key).refusal_streak = 0

    def next_sorry_opener(self, key: str) -> int:
        with self._lock:
            entry = self._get(key)
            idx = entry.sorry_cursor
            entry.sorry_cursor += 1
            return idx

    def format_reply(
        self,
        key: str,
        kind: str,
        language_code: str = "te-IN",
        state: str = "IDLE",
        cleared_count: int = 0,
        total_count: int = 0,
    ) -> str:
        lang = _lang_key(language_code)
        with self._lock:
            entry = self._get(key)
            if kind == "identity":
                first_ask = entry.identity_asked == 0
                entry.identity_asked += 1
                entry.refusal_streak = 0
                base = IDENTITY_FULL[lang] if first_ask else IDENTITY_SHORT[lang]
                if state == "RETURNING":
                    return f"{base} {state_reminder(state, cleared_count, total_count, lang)}"
                return base
            if kind == "greeting":
                base = GREETING_REPLY[lang]
                if state in ("ACTIVE", "RETURNING"):
                    return f"{base} {state_reminder(state, cleared_count, total_count, lang)}"
                return base
            if kind == "gratitude_farewell":
                pool = GRATITUDE_REPLY[lang]
                base = pool[entry.gratitude_cursor % len(pool)]
                entry.gratitude_cursor += 1
                if state == "ACTIVE":
                    extra = {
                        "te-IN": "గమనిక: మీ పర్మిట్ ఇంకా యాక్టివ్ (ACTIVE) లో ఉంది — సరైన భద్రతా జాగ్రత్తలతోనే పని చేయండి.",
                        "hi-IN": "ध्यान दें: परमिट अभी भी सक्रिय (ACTIVE) है — उचित सुरक्षा सावधानियों के साथ ही काम करें।",
                        "en-IN": "Permit is still ACTIVE — please work with proper safety precautions.",
                    }[lang]
                    return f"{base} {extra}"
                if state == "RETURNING":
                    extra = {
                        "te-IN": f"సిబ్బంది నిర్ధారణలు ఇంకా పెండింగ్‌లో ఉన్నాయి ({cleared_count}/{total_count}), LC ఇంకా రిటర్న్ కాలేదు — దయచేసి రిటర్న్ పూర్తి చేయండి.",
                        "hi-IN": f"कर्मचारी पुष्टि अभी बाकी है ({cleared_count}/{total_count}), LC अभी वापस नहीं हुई है — कृपया वापसी पूरी करें।",
                        "en-IN": f"Crew confirmations pending {cleared_count}/{total_count}, LC not returned yet — please complete return.",
                    }[lang]
                    return f"{base} {extra}"
                return base
            if kind == "electrical_redirect":
                base = ELECTRICAL_REDIRECT[lang]
                if state in ("ACTIVE", "RETURNING"):
                    return f"{base} {state_reminder(state, cleared_count, total_count, lang)}"
                return base
            if kind == "abuse_refusal":
                return ABUSE_REFUSAL[lang]
            # Default: off_topic_refusal with deterministic rotation + escalation
            entry.refusal_streak += 1
            streak = entry.refusal_streak
            if streak <= 2:
                pool = REFUSAL_FULL[lang]
                base = pool[entry.refusal_cursor % len(pool)]
                entry.refusal_cursor += 1
            elif streak <= 4:
                pool = REFUSAL_SHORT[lang]
                base = pool[entry.refusal_cursor % len(pool)]
                entry.refusal_cursor += 1
            else:
                base = REFUSAL_FIRM[lang]
            if state in ("ACTIVE", "RETURNING"):
                return f"{base} {state_reminder(state, cleared_count, total_count, lang)}"
            return base
