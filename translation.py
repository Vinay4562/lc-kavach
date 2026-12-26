"""Advisory-only Mayura translation for authenticated operator text."""
import logging
import os

from sarvamai import SarvamAI

MODEL = "mayura:v1"
LANGUAGES = {
    "bn-IN": "Bengali",
    "en-IN": "English",
    "gu-IN": "Gujarati",
    "hi-IN": "Hindi",
    "kn-IN": "Kannada",
    "ml-IN": "Malayalam",
    "mr-IN": "Marathi",
    "od-IN": "Odia",
    "pa-IN": "Punjabi",
    "ta-IN": "Tamil",
    "te-IN": "Telugu",
}
SOURCE_LANGUAGES = {"auto": "Automatic detection", **LANGUAGES}
MODES = {"formal", "modern-colloquial", "classic-colloquial", "code-mixed"}
OUTPUT_SCRIPTS = {"roman", "fully-native", "spoken-form-in-native"}
NUMERALS_FORMATS = {"international", "native"}
SPEAKER_GENDERS = {"Male", "Female"}


class TranslationUnavailable(Exception):
    """Provider configuration or translation failed safely."""


def translate_text(*, text, source_language_code, target_language_code,
                   mode="formal", output_script="fully-native",
                   numerals_format="international", speaker_gender=None):
    key = os.getenv("SARVAM_API_KEY")
    if not key:
        raise TranslationUnavailable("Translation service is not configured.")
    if os.getenv("LC_MAYURA_ENABLED", "off").strip().lower() not in {"1", "true", "on", "yes"}:
        raise TranslationUnavailable("Mayura translation is disabled by configuration.")
    try:
        sarvam = SarvamAI(api_subscription_key=key, timeout=12.0)
        kwargs = {
            "input": text,
            "source_language_code": source_language_code,
            "target_language_code": target_language_code,
            "model": MODEL,
            "mode": mode,
            "output_script": output_script,
            "numerals_format": numerals_format,
            "request_options": {"max_retries": 0},
        }
        if speaker_gender:
            kwargs["speaker_gender"] = speaker_gender
        response = sarvam.text.translate(**kwargs)
        translated = getattr(response, "translated_text", None)
        detected_source = getattr(response, "source_language_code", None)
        if not isinstance(translated, str) or not translated.strip():
            raise TranslationUnavailable("Translation returned no usable text.")
        return {"translated_text": translated.strip(),
                "source_language_code": detected_source or source_language_code,
                "target_language_code": target_language_code,
                "model": MODEL}
    except TranslationUnavailable:
        raise
    except Exception as exc:
        # Log only the exception type; never log source text, output, or provider bodies.
        logging.getLogger("lckavach").warning("Mayura translation failed (%s)", type(exc).__name__)
        raise TranslationUnavailable("Translation service is temporarily unavailable.") from exc
