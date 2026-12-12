"""Tokenisation that works for English, Hindi and Marathi.

Python's `\\w` does not match Devanagari vowel signs (matras), so a regex word
split breaks Hindi/Marathi words apart. Instead we split only on whitespace,
punctuation and symbols, which keeps combining marks attached to their letters.
"""
import unicodedata

_SPLIT_CATEGORIES = ("Z", "P", "S", "C")

# Deliberately small; extend with care, since dropping a meaningful word harms recall.
STOPWORDS = {
    # English
    "a", "an", "the", "is", "are", "was", "were", "be", "to", "of", "in", "on", "for", "and", "or",
    "what", "which", "who", "how", "can", "i", "me", "my", "we", "you", "it", "this", "that", "do",
    "does", "with", "about", "any", "there", "please", "tell", "give", "am", "will", "should", "if",
    # Hindi
    "का", "की", "के", "है", "हैं", "में", "से", "को", "और", "या", "क्या", "कौन", "मैं", "मुझे", "मेरा",
    "यह", "वह", "पर", "लिए", "कैसे", "कर", "हो",
    # Marathi
    "आहे", "आहेत", "व", "आणि", "किंवा", "मी", "मला", "माझा", "माझी", "कोणती", "कोणत्या", "काय",
    "हे", "ते", "या", "ला", "ची", "चा", "चे", "साठी", "कसे", "मध्ये",
}


def tokenize(text: str) -> list[str]:
    text = unicodedata.normalize("NFC", text).casefold()
    tokens: list[str] = []
    current: list[str] = []
    for ch in text:
        if unicodedata.category(ch)[0] in _SPLIT_CATEGORIES:
            if current:
                tokens.append("".join(current))
                current = []
        else:
            current.append(ch)
    if current:
        tokens.append("".join(current))
    return tokens


def _fold_plural(token: str) -> str:
    """Light English plural folding (fees -> fee). Applied identically to queries and documents."""
    if token.isascii() and token.isalpha() and len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def content_tokens(text: str) -> list[str]:
    return [_fold_plural(t) for t in tokenize(text) if t not in STOPWORDS]
