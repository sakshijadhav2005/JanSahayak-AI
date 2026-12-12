"""Cross-lingual search terms (en / hi / mr).

Lexical search can't match "शिष्यवृत्ती" to "scholarship". This glossary lets the retriever
run the same question in the other languages, one concept at a time. Each translated query
must pass the usual coverage checks on its own, so this widens recall without weakening
abstention.

NEEDS NATIVE-SPEAKER REVIEW before production. Add terms the way people actually ask.
The first term per language is the one used when the corpus has none of them.
"""
from __future__ import annotations

from collections.abc import Callable

from app.services.retrieval.text import content_tokens

LANGS = ("en", "hi", "mr")

GLOSSARY: tuple[dict[str, tuple[str, ...]], ...] = (
    {"en": ("scholarship",), "hi": ("छात्रवृत्ति",), "mr": ("शिष्यवृत्ती",)},
    {"en": ("income",), "hi": ("आय",), "mr": ("उत्पन्न",)},
    {"en": ("certificate",), "hi": ("प्रमाणपत्र", "प्रमाण"), "mr": ("प्रमाणपत्र", "दाखला")},
    {"en": ("document",), "hi": ("दस्तावेज़", "दस्तावेज"), "mr": ("कागदपत्रे", "कागदपत्र")},
    {"en": ("apply", "application"), "hi": ("आवेदन",), "mr": ("अर्ज",)},
    {"en": ("eligibility", "eligible"), "hi": ("पात्रता", "पात्र"), "mr": ("पात्रता", "पात्र")},
    {"en": ("age",), "hi": ("आयु", "उम्र"), "mr": ("वय",)},
    {"en": ("farmer",), "hi": ("किसान",), "mr": ("शेतकरी",)},
    {"en": ("woman", "women"), "hi": ("महिला",), "mr": ("महिला", "स्त्री")},
    {"en": ("girl",), "hi": ("बालिका", "लड़की"), "mr": ("मुलगी",)},
    {"en": ("student",), "hi": ("छात्र", "विद्यार्थी"), "mr": ("विद्यार्थी",)},
    {"en": ("caste",), "hi": ("जाति",), "mr": ("जात",)},
    {"en": ("domicile", "resident", "residence"), "hi": ("अधिवास", "निवास"), "mr": ("अधिवास", "रहिवासी")},
    {"en": ("disability", "disabled"), "hi": ("दिव्यांग", "विकलांग"), "mr": ("दिव्यांग", "अपंग")},
    {"en": ("pension",), "hi": ("पेंशन",), "mr": ("निवृत्तीवेतन", "पेन्शन")},
    {"en": ("loan",), "hi": ("ऋण", "लोन"), "mr": ("कर्ज",)},
    {"en": ("subsidy", "grant"), "hi": ("अनुदान", "सब्सिडी"), "mr": ("अनुदान",)},
    {"en": ("housing", "house"), "hi": ("आवास", "मकान"), "mr": ("घरकुल", "घर")},
    {"en": ("health",), "hi": ("स्वास्थ्य",), "mr": ("आरोग्य",)},
    {"en": ("insurance",), "hi": ("बीमा",), "mr": ("विमा",)},
    {"en": ("education",), "hi": ("शिक्षा",), "mr": ("शिक्षण",)},
    {"en": ("fee",), "hi": ("शुल्क", "फीस"), "mr": ("शुल्क", "फी")},
    {"en": ("hospital",), "hi": ("अस्पताल",), "mr": ("रुग्णालय", "दवाखाना")},
    {"en": ("widow",), "hi": ("विधवा",), "mr": ("विधवा",)},
    {"en": ("senior",), "hi": ("वरिष्ठ",), "mr": ("ज्येष्ठ",)},
    {"en": ("family",), "hi": ("परिवार",), "mr": ("कुटुंब",)},
    {"en": ("annual",), "hi": ("वार्षिक",), "mr": ("वार्षिक",)},
    {"en": ("benefit",), "hi": ("लाभ",), "mr": ("लाभ",)},
    {"en": ("amount",), "hi": ("राशि",), "mr": ("रक्कम",)},
    {"en": ("marriage",), "hi": ("विवाह",), "mr": ("विवाह", "लग्न")},
    {"en": ("unemployment", "unemployed"), "hi": ("बेरोजगारी", "बेरोजगार"), "mr": ("बेरोजगारी", "बेरोजगार")},
    {"en": ("employment", "job"), "hi": ("रोजगार",), "mr": ("रोजगार", "नोकरी")},
    {"en": ("training",), "hi": ("प्रशिक्षण",), "mr": ("प्रशिक्षण",)},
    {"en": ("crop",), "hi": ("फसल",), "mr": ("पीक",)},
    {"en": ("land",), "hi": ("भूमि", "जमीन"), "mr": ("जमीन",)},
    {"en": ("ration",), "hi": ("राशन",), "mr": ("रेशन",)},
    {"en": ("hostel",), "hi": ("छात्रावास",), "mr": ("वसतिगृह",)},
    {"en": ("tribal",), "hi": ("आदिवासी",), "mr": ("आदिवासी",)},
    {"en": ("minority",), "hi": ("अल्पसंख्यक",), "mr": ("अल्पसंख्याक",)},
    {"en": ("pregnant", "maternity"), "hi": ("गर्भवती", "मातृत्व"), "mr": ("गर्भवती", "मातृत्व")},
    {"en": ("business",), "hi": ("व्यवसाय",), "mr": ("व्यवसाय",)},
    {"en": ("deadline",), "hi": ("समयसीमा",), "mr": ("मुदत",)},
    {"en": ("form",), "hi": ("फॉर्म", "प्रपत्र"), "mr": ("फॉर्म",)},
)

# Devanagari words take suffixes ("शिष्यवृत्तीसाठी" = for the scholarship), so a query token
# matches a term it starts with. Short terms must match exactly ("आय" is not "आयु").
MIN_PREFIX_CHARS = 4
MIN_TRANSLATED_SHARE = 0.5  # skip a translation that leaves most of the question behind


def _norm(term: str) -> str:
    toks = content_tokens(term)
    return toks[0] if toks else term.casefold()


_INDEX: list[tuple[int, str]] = [(i, _norm(t)) for i, g in enumerate(GLOSSARY) for ts in g.values() for t in ts]


def _concept_of(token: str) -> int | None:
    for i, term in _INDEX:
        if token == term or (len(term) >= MIN_PREFIX_CHARS and not term.isascii() and token.startswith(term)):
            return i
    return None


def cross_lingual_variants(query: str, in_corpus: Callable[[str], bool]) -> list[str]:
    """The question re-expressed in each language, one term per concept.
    A term the corpus actually uses is preferred; otherwise the first term stands in,
    so a concept the corpus lacks still counts against coverage."""
    tokens = list(dict.fromkeys(content_tokens(query)))
    if not tokens:
        return []
    concepts = [c for c in (_concept_of(t) for t in tokens) if c is not None]
    if not concepts or len(concepts) / len(tokens) < MIN_TRANSLATED_SHARE:
        return []
    concepts = list(dict.fromkeys(concepts))
    own = set(tokens)
    out = []
    for lang in LANGS:
        terms = []
        for c in concepts:
            options = [_norm(t) for t in GLOSSARY[c][lang]]
            terms.append(next((t for t in options if in_corpus(t)), options[0]))
        if not set(terms) <= own:  # adds nothing the original query doesn't already have
            out.append(" ".join(terms))
    return out
