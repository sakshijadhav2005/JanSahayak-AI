"""Fixed user-facing strings in English, Hindi and Marathi.

The Hindi and Marathi text needs review by a native speaker before release
(guide section 17: language quality). Keep the wording plain.
"""

MESSAGES: dict[str, dict[str, str]] = {
    "disclaimer": {
        "en": "This is informational guidance only. The issuing government department makes the final decision.",
        "hi": "यह केवल जानकारी के लिए मार्गदर्शन है। अंतिम निर्णय संबंधित सरकारी विभाग ही लेता है।",
        "mr": "हे फक्त माहितीसाठी मार्गदर्शन आहे. अंतिम निर्णय संबंधित शासकीय विभागच घेतो.",
    },
    "no_evidence": {
        "en": "I could not find this in the approved official documents I have. "
              "Could you tell me the scheme name or describe what kind of help you need?",
        "hi": "मेरे पास उपलब्ध स्वीकृत सरकारी दस्तावेज़ों में यह जानकारी नहीं मिली। "
              "कृपया योजना का नाम बताएं या बताएं कि आपको किस प्रकार की सहायता चाहिए।",
        "mr": "माझ्याकडील मंजूर शासकीय दस्तऐवजांमध्ये ही माहिती सापडली नाही. "
              "कृपया योजनेचे नाव सांगा किंवा तुम्हाला कोणत्या प्रकारची मदत हवी आहे ते सांगा.",
    },
    "extractive_lead": {
        "en": "Here is what the official documents say:",
        "hi": "आधिकारिक दस्तावेज़ों में यह लिखा है:",
        "mr": "अधिकृत दस्तऐवजांमध्ये असे नमूद आहे:",
    },
    "source_language_note": {
        "en": "Quoted in the document's original language.",
        "hi": "दस्तावेज़ की मूल भाषा में उद्धृत।",
        "mr": "दस्तऐवजाच्या मूळ भाषेत उद्धृत.",
    },
    "checklist_documents": {
        "en": "Documents to keep ready, from the reviewed checklist for this scheme:",
        "hi": "इस योजना की जाँची गई सूची के अनुसार तैयार रखने वाले दस्तावेज़:",
        "mr": "या योजनेच्या तपासलेल्या यादीनुसार तयार ठेवायची कागदपत्रे:",
    },
    "checklist_steps": {
        "en": "How to apply, from the reviewed steps for this scheme:",
        "hi": "आवेदन कैसे करें, इस योजना के जाँचे गए चरणों के अनुसार:",
        "mr": "अर्ज कसा करावा, या योजनेच्या तपासलेल्या पायऱ्यांनुसार:",
    },
    "translated_note": {
        "en": "Translated automatically from the official document. The quoted original is under Sources.",
        "hi": "आधिकारिक दस्तावेज़ से अपने-आप अनुवादित। मूल उद्धरण स्रोतों में है।",
        "mr": "अधिकृत दस्तऐवजातून आपोआप अनुवादित. मूळ उतारा स्रोतांमध्ये आहे.",
    },
    "ask_scheme": {
        "en": "Which scheme would you like me to check your eligibility for?",
        "hi": "आप किस योजना के लिए अपनी पात्रता जाँचना चाहते हैं?",
        "mr": "कोणत्या योजनेसाठी तुमची पात्रता तपासायची आहे?",
    },
    "elig_POTENTIALLY_MATCHED": {
        "en": "Based on what you told me, you potentially match the reviewed criteria. "
              "Only the department can confirm eligibility.",
        "hi": "आपकी दी गई जानकारी के अनुसार आप समीक्षा किए गए मानदंडों से संभवतः मेल खाते हैं। "
              "पात्रता की पुष्टि केवल विभाग कर सकता है।",
        "mr": "तुम्ही दिलेल्या माहितीनुसार तुम्ही तपासलेल्या निकषांशी कदाचित जुळता. "
              "पात्रतेची खात्री फक्त विभागच करू शकतो.",
    },
    "elig_NOT_MATCHED": {
        "en": "At least one reviewed condition does not match the details you gave.",
        "hi": "आपकी दी गई जानकारी कम से कम एक समीक्षित शर्त से मेल नहीं खाती।",
        "mr": "तुम्ही दिलेली माहिती किमान एका तपासलेल्या अटीशी जुळत नाही.",
    },
    "elig_NEEDS_INFORMATION": {
        "en": "I need a few more details before I can check this.",
        "hi": "जाँच करने के लिए मुझे कुछ और जानकारी चाहिए।",
        "mr": "हे तपासण्यासाठी मला आणखी काही माहिती हवी आहे.",
    },
    "elig_RULE_NOT_REVIEWED": {
        "en": "The eligibility rules for this scheme have not been reviewed yet, so I cannot check them automatically.",
        "hi": "इस योजना के पात्रता नियमों की अभी समीक्षा नहीं हुई है, इसलिए मैं इन्हें स्वतः नहीं जाँच सकता।",
        "mr": "या योजनेचे पात्रता नियम अद्याप तपासलेले नाहीत, त्यामुळे मी ते आपोआप तपासू शकत नाही.",
    },
    "elig_RULE_NOT_IN_EFFECT": {
        "en": "The reviewed rules I have for this scheme are not in effect today. Please check the official portal.",
        "hi": "इस योजना के मेरे पास मौजूद समीक्षित नियम आज लागू नहीं हैं। कृपया आधिकारिक पोर्टल देखें।",
        "mr": "या योजनेचे माझ्याकडील तपासलेले नियम आज लागू नाहीत. कृपया अधिकृत पोर्टल पहा.",
    },
    "elig_CONFLICTING_RULES": {
        "en": "Official sources for this scheme currently disagree. A reviewer needs to resolve this before I can check it.",
        "hi": "इस योजना के आधिकारिक स्रोतों में अभी विरोधाभास है। जाँच से पहले समीक्षक को इसे सुलझाना होगा।",
        "mr": "या योजनेच्या अधिकृत स्रोतांमध्ये सध्या विसंगती आहे. तपासण्यापूर्वी समीक्षकाने ती सोडवणे आवश्यक आहे.",
    },
    "elig_NO_RULES": {
        "en": "I do not have reviewed eligibility rules for this scheme yet.",
        "hi": "इस योजना के लिए मेरे पास अभी समीक्षित पात्रता नियम नहीं हैं।",
        "mr": "या योजनेसाठी माझ्याकडे अद्याप तपासलेले पात्रता नियम नाहीत.",
    },
    "alert_title": {
        "en": "Scheme information updated",
        "hi": "योजना की जानकारी अपडेट हुई",
        "mr": "योजनेची माहिती अद्ययावत झाली",
    },
    "alert_body": {
        "en": "{name} has newly reviewed information. Open to see what changed.",
        "hi": "{name} की समीक्षित जानकारी में बदलाव हुआ है। देखने के लिए खोलें।",
        "mr": "{name} ची तपासलेली माहिती बदलली आहे. पाहण्यासाठी उघडा.",
    },
}

LANGUAGES = ("en", "hi", "mr")


def msg(key: str, language: str) -> str:
    entry = MESSAGES[key]
    return entry.get(language) or entry["en"]
