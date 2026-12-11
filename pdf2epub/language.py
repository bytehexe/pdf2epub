"""Guess the language of a text from its most frequent words."""
import re
from typing import Optional

# Only words that are common in one of these languages and not in the others,
# so "in", "an", "was" or "des" are missing on purpose
STOP_WORDS = {
    "en": frozenset("the and of to is that with for this are from which be have not "
                    "it they we you by or but his can has were their".split()),
    "de": frozenset("der die und das ist nicht mit ein eine einer den dem von zu auf für "
                    "sich auch werden wird sind oder aber wie nach bei über".split()),
    "fr": frozenset("le la les et est une que qui dans pour pas du sur avec au aux ce "
                    "cette il elle ne sont mais ou être plus".split()),
}

# Fewer hits than this, or no clear winner, is no basis for a guess
MIN_HITS = 10
MIN_LEAD = 2


def detect_language(text: str) -> Optional[str]:
    """Return "en", "de" or "fr", or None if the text doesn't clearly show one."""
    words = re.findall(r"[^\W\d_]+", text.lower())
    hits = {language: sum(word in stop_words for word in words)
            for language, stop_words in STOP_WORDS.items()}
    best, second = sorted(hits, key=hits.get, reverse=True)[:2]
    if hits[best] < MIN_HITS or hits[best] < MIN_LEAD * hits[second]:
        return None
    return best
