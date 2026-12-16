"""
Language detection and on-demand translation (English / French).

Questions are retrieved and answered in their own language, so translation only
happens when a user asks for it. It uses the configured LLM; Google Translate is
used only when ALLOW_EXTERNAL_TRANSLATION is set.
"""
from __future__ import annotations

import logging
import re

import config

_logger = logging.getLogger(__name__)

# Only words that do not exist in the other language.
_FR = frozenset(
    "le la les des du est sont avec pour dans par une un qui que ce cette ces il elle nous vous "
    "ils elles mais ou et donc quand où très aussi même après avant sans entre depuis pendant "
    "comment pourquoi quel quelle quels quelles au aux sur je tu mon ma mes ses leur leurs pas "
    "être avoir fait faire peut doit quoi combien puis".split()
)
_EN = frozenset(
    "the is are was were with for in this that these those he she we you they but and so when "
    "where very also same after before without between since during how why what which who my "
    "your their not be have has do does can must should of to from it its an by if there".split()
)
_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)
_FR_ACCENTS = re.compile(r"[àâçéèêëîïôûùœ]", re.IGNORECASE)
_FR_ELISION = re.compile(r"\b(?:l|d|j|qu|n|s|c|m|t)['’]\w", re.IGNORECASE)


def detect_language(text: str) -> str:
    """Return 'fr' or 'en'. Works offline, is deterministic and handles short questions."""
    if not text or not text.strip():
        return config.DEFAULT_LANGUAGE
    words = [w.lower() for w in _WORD.findall(text[:5000])]
    fr = sum(w in _FR for w in words) + len(_FR_ELISION.findall(text[:5000]))
    en = sum(w in _EN for w in words)
    if fr != en:
        return "fr" if fr > en else "en"
    if _FR_ACCENTS.search(text):
        return "fr"
    if len(words) >= 4:      # langdetect is unreliable on a couple of words
        try:
            from langdetect import DetectorFactory, detect_langs
            DetectorFactory.seed = 0
            probs = {p.lang: p.prob for p in detect_langs(text)}
            if probs.get("fr", 0) > probs.get("en", 0):
                return "fr"
        except Exception as e:
            _logger.debug("langdetect failed: %s", e)
    return "en"


def translate_text(text: str, source: str, target: str) -> str:
    """Translate between 'en' and 'fr'. Raises if the provider fails."""
    if source == target or not text.strip():
        return text
    if config.ALLOW_EXTERNAL_TRANSLATION:
        from deep_translator import GoogleTranslator
        translator = GoogleTranslator(source=source, target=target)
        return "\n\n".join(
            (translator.translate(p) or p) if p.strip() else p for p in text.split("\n\n"))

    from core.generate.generator import translate
    return translate(text, target)


def translate_on_demand(text: str, target: str) -> str:
    """Translate text to the target language ('en' or 'fr')."""
    return translate_text(text, detect_language(text), target)
