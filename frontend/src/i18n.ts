import { createContext, useContext } from "react";
import type { Lang } from "./api";

// Hindi and Marathi strings need native-speaker review before release.
const STRINGS = {
  namaste: { en: "Namaste", hi: "नमस्ते", mr: "नमस्कार" },
  homeLead: {
    en: "Find schemes you may qualify for, with the official rules behind every answer.",
    hi: "ऐसी योजनाएं खोजें जिनके लिए आप पात्र हो सकते हैं, हर उत्तर के साथ आधिकारिक नियम।",
    mr: "तुम्ही पात्र असू शकाल अशा योजना शोधा, प्रत्येक उत्तरासोबत अधिकृत नियम.",
  },
  searchSchemes: { en: "Search schemes", hi: "योजनाएं खोजें", mr: "योजना शोधा" },
  checkEligibility: { en: "Check eligibility", hi: "पात्रता जाँचें", mr: "पात्रता तपासा" },
  savedSchemes: { en: "Saved schemes", hi: "सहेजी गई योजनाएं", mr: "जतन केलेल्या योजना" },
  askTitle: { en: "Ask in your own words", hi: "अपने शब्दों में पूछें", mr: "तुमच्या शब्दांत विचारा" },
  askBody: {
    en: "Answers come from official documents, with the page they came from.",
    hi: "उत्तर आधिकारिक दस्तावेज़ों से, पृष्ठ संख्या के साथ।",
    mr: "उत्तरे अधिकृत दस्तऐवजांतून, पान क्रमांकासह.",
  },
  allSchemes: { en: "Schemes", hi: "योजनाएं", mr: "योजना" },
  noSchemes: {
    en: "No schemes have been added yet. Ask a question to search the official documents.",
    hi: "अभी कोई योजना जोड़ी नहीं गई है। आधिकारिक दस्तावेज़ खोजने के लिए प्रश्न पूछें।",
    mr: "अद्याप कोणतीही योजना जोडलेली नाही. अधिकृत दस्तऐवज शोधण्यासाठी प्रश्न विचारा.",
  },
  noMatch: { en: "No scheme matches that search.", hi: "इस खोज से कोई योजना मेल नहीं खाती।", mr: "या शोधाशी कोणतीही योजना जुळत नाही." },
  noSaved: {
    en: "Nothing saved yet. Tap the heart on a scheme to keep it here.",
    hi: "अभी कुछ सहेजा नहीं गया। किसी योजना पर दिल का निशान दबाकर उसे यहाँ रखें।",
    mr: "अद्याप काही जतन केलेले नाही. योजनेवरील हृदय चिन्ह दाबून ती येथे ठेवा.",
  },
  pickToCheck: {
    en: "Pick a scheme to check against its reviewed rules.",
    hi: "समीक्षित नियमों से जाँचने के लिए योजना चुनें।",
    mr: "तपासलेल्या नियमांनुसार तपासण्यासाठी योजना निवडा.",
  },
  back: { en: "Back", hi: "वापस", mr: "मागे" },
  share: { en: "Share", hi: "साझा करें", mr: "शेअर करा" },
  linkCopied: { en: "Link copied", hi: "लिंक कॉपी हुआ", mr: "लिंक कॉपी झाली" },
  save: { en: "Save scheme", hi: "योजना सहेजें", mr: "योजना जतन करा" },
  unsave: { en: "Remove from saved", hi: "सहेजी गई से हटाएं", mr: "जतन यादीतून काढा" },
  openScheme: { en: "Open scheme", hi: "योजना खोलें", mr: "योजना उघडा" },
  mayQualifyBanner: {
    en: "Answer a few questions to see if you may qualify.",
    hi: "कुछ प्रश्नों के उत्तर दें और देखें कि क्या आप पात्र हो सकते हैं।",
    mr: "काही प्रश्नांची उत्तरे द्या आणि तुम्ही पात्र असू शकता का ते पहा.",
  },
  about: { en: "About the scheme", hi: "योजना के बारे में", mr: "योजनेविषयी" },
  eligibility: { en: "Who can apply", hi: "कौन आवेदन कर सकता है", mr: "कोण अर्ज करू शकतो" },
  documents: { en: "Documents", hi: "दस्तावेज़", mr: "कागदपत्रे" },
  application: { en: "How to apply", hi: "आवेदन कैसे करें", mr: "अर्ज कसा करावा" },
  checkMine: { en: "Check my eligibility", hi: "मेरी पात्रता जाँचें", mr: "माझी पात्रता तपासा" },
  sectionEmpty: {
    en: "The official document for this scheme has no section on this. Try asking a question instead.",
    hi: "इस योजना के आधिकारिक दस्तावेज़ में इस पर कोई खंड नहीं है। इसके बजाय प्रश्न पूछकर देखें।",
    mr: "या योजनेच्या अधिकृत दस्तऐवजात याविषयी विभाग नाही. त्याऐवजी प्रश्न विचारून पहा.",
  },
  checklistReviewed: {
    en: "Checked by our reviewers against the official document.",
    hi: "हमारे समीक्षकों ने इसे आधिकारिक दस्तावेज़ से मिलाकर जाँचा है।",
    mr: "आमच्या तपासणाऱ्यांनी अधिकृत दस्तऐवजाशी जुळवून तपासले आहे.",
  },
  showOfficialText: { en: "Show the official text", hi: "आधिकारिक पाठ दिखाएँ", mr: "अधिकृत मजकूर दाखवा" },
  officialPortal: { en: "Official website", hi: "आधिकारिक वेबसाइट", mr: "अधिकृत संकेतस्थळ" },
  alertFollow: { en: "Tell me when this changes", hi: "बदलाव होने पर मुझे बताएं", mr: "बदल झाल्यावर मला कळवा" },
  alertOn: { en: "Alerts on for this scheme", hi: "इस योजना के लिए सूचनाएं चालू हैं", mr: "या योजनेसाठी सूचना चालू आहेत" },
  alertStart: { en: "Turn on", hi: "चालू करें", mr: "चालू करा" },
  alertStop: { en: "Turn off", hi: "बंद करें", mr: "बंद करा" },
  alertPrivacy: {
    en: "You'll get a phone or browser notification when reviewed details change. We don't ask for your name or number.",
    hi: "समीक्षित जानकारी बदलने पर आपको फ़ोन या ब्राउज़र पर सूचना मिलेगी। हम आपका नाम या नंबर नहीं मांगते।",
    mr: "तपासलेली माहिती बदलल्यावर फोन किंवा ब्राउझरवर सूचना मिळेल. आम्ही तुमचे नाव किंवा नंबर विचारत नाही.",
  },
  alertBlocked: {
    en: "Notifications are blocked for this site. Allow them in your browser settings to get alerts.",
    hi: "इस साइट के लिए सूचनाएं बंद हैं। सूचनाएं पाने के लिए ब्राउज़र सेटिंग में अनुमति दें।",
    mr: "या साइटसाठी सूचना बंद आहेत. सूचना मिळवण्यासाठी ब्राउझर सेटिंगमध्ये परवानगी द्या.",
  },
  alertUnsupported: {
    en: "This browser didn't allow alerts. Try Chrome, Edge, Firefox or Safari outside a private window, or save the scheme instead.",
    hi: "इस ब्राउज़र ने सूचनाओं की अनुमति नहीं दी। प्राइवेट विंडो के बाहर Chrome, Edge, Firefox या Safari आज़माएं, या योजना सेव कर लें।",
    mr: "या ब्राउझरने सूचनांना परवानगी दिली नाही. खासगी विंडोबाहेर Chrome, Edge, Firefox किंवा Safari वापरून पाहा, किंवा योजना सेव्ह करा.",
  },
  alertFailed: {
    en: "Couldn't change alerts. Check your connection and try again.",
    hi: "सूचना सेटिंग नहीं बदली जा सकी। कनेक्शन जांचकर फिर से कोशिश करें।",
    mr: "सूचना सेटिंग बदलता आली नाही. कनेक्शन तपासून पुन्हा प्रयत्न करा.",
  },
  loading: { en: "Loading…", hi: "लोड हो रहा है…", mr: "लोड होत आहे…" },
  tabHome: { en: "Home", hi: "होम", mr: "मुख्य" },
  tabAsk: { en: "Ask", hi: "पूछें", mr: "विचारा" },
  placeholder: {
    en: "e.g. Which scholarships are there for college students?",
    hi: "जैसे: कॉलेज के छात्रों के लिए कौन सी छात्रवृत्तियां हैं?",
    mr: "उदा. महाविद्यालयीन विद्यार्थ्यांसाठी कोणत्या शिष्यवृत्ती आहेत?",
  },
  send: { en: "Ask", hi: "पूछें", mr: "विचारा" },
  askEmpty: {
    en: "Describe your situation or name a scheme. Leave out Aadhaar, bank details and passwords.",
    hi: "अपनी स्थिति बताएं या योजना का नाम लिखें। आधार, बैंक विवरण और पासवर्ड न लिखें।",
    mr: "तुमची परिस्थिती सांगा किंवा योजनेचे नाव लिहा. आधार, बँक तपशील आणि पासवर्ड लिहू नका.",
  },
  thinking: { en: "Searching official documents…", hi: "आधिकारिक दस्तावेज़ खोजे जा रहे हैं…", mr: "अधिकृत दस्तऐवज शोधत आहे…" },
  sources: { en: "Sources", hi: "स्रोत", mr: "स्रोत" },
  page: { en: "Page", hi: "पृष्ठ", mr: "पान" },
  openSource: { en: "Open official source", hi: "आधिकारिक स्रोत खोलें", mr: "अधिकृत स्रोत उघडा" },
  effective: { en: "In effect from", hi: "लागू तिथि", mr: "लागू दिनांक" },
  version: { en: "Version", hi: "संस्करण", mr: "आवृत्ती" },
  helpful: { en: "Helpful", hi: "उपयोगी", mr: "उपयुक्त" },
  notHelpful: { en: "Not helpful", hi: "उपयोगी नहीं", mr: "उपयुक्त नाही" },
  thanks: { en: "Thanks for the feedback.", hi: "प्रतिक्रिया के लिए धन्यवाद।", mr: "अभिप्रायाबद्दल धन्यवाद." },
  quoted: {
    en: "Quoted from the official document",
    hi: "आधिकारिक दस्तावेज़ से उद्धृत",
    mr: "अधिकृत दस्तऐवजातून उद्धृत",
  },
  updated: { en: "Updated", hi: "अपडेट हुआ", mr: "अद्ययावत" },
  updatedHint: {
    en: "Reviewed information changed since you last opened it.",
    hi: "पिछली बार खोलने के बाद जाँची गई जानकारी बदली है।",
    mr: "तुम्ही शेवटचे उघडल्यानंतर तपासलेली माहिती बदलली आहे.",
  },
  compare: { en: "Compare", hi: "तुलना करें", mr: "तुलना करा" },
  compareTitle: { en: "Compare schemes", hi: "योजनाओं की तुलना", mr: "योजनांची तुलना" },
  comparePick: { en: "Pick 2 or 3 saved schemes.", hi: "2 या 3 सहेजी गई योजनाएँ चुनें।", mr: "2 किंवा 3 जतन केलेल्या योजना निवडा." },
  compareCount: { en: "Compare {n}", hi: "{n} की तुलना करें", mr: "{n} ची तुलना करा" },
  cancel: { en: "Cancel", hi: "रद्द करें", mr: "रद्द करा" },
  notReviewed: { en: "Not reviewed yet", hi: "अभी जाँचा नहीं गया", mr: "अजून तपासलेले नाही" },
  compareNote: {
    en: "Only information our reviewers have checked against official documents is shown. The department decides who qualifies.",
    hi: "केवल वही जानकारी दिखाई गई है जिसे हमारे समीक्षकों ने आधिकारिक दस्तावेज़ों से जाँचा है। पात्रता का निर्णय विभाग करता है।",
    mr: "फक्त आमच्या तपासणाऱ्यांनी अधिकृत दस्तऐवजांशी तपासलेली माहिती दाखवली आहे. पात्रतेचा निर्णय विभाग घेतो.",
  },
  speak: { en: "Speak your question", hi: "अपना प्रश्न बोलें", mr: "तुमचा प्रश्न बोला" },
  stopSpeaking: { en: "Stop listening", hi: "सुनना बंद करें", mr: "ऐकणे थांबवा" },
  voiceNote: {
    en: "Voice typing uses your browser's speech service, which may send your voice to its provider. Don't say Aadhaar or bank numbers.",
    hi: "बोलकर लिखना आपके ब्राउज़र की वाक् सेवा से होता है, जो आपकी आवाज़ उसके प्रदाता को भेज सकती है। आधार या बैंक नंबर न बोलें।",
    mr: "बोलून लिहिणे तुमच्या ब्राउझरच्या भाषण सेवेद्वारे होते, जी तुमचा आवाज तिच्या पुरवठादाराकडे पाठवू शकते. आधार किंवा बँक क्रमांक बोलू नका.",
  },
  listen: { en: "Listen", hi: "सुनें", mr: "ऐका" },
  stopAudio: { en: "Stop", hi: "रोकें", mr: "थांबवा" },
  privacy: {
    en: "Don't enter Aadhaar numbers, bank details or passwords. No account needed.",
    hi: "आधार नंबर, बैंक विवरण या पासवर्ड न डालें। खाता बनाने की ज़रूरत नहीं।",
    mr: "आधार क्रमांक, बँक तपशील किंवा पासवर्ड टाकू नका. खाते आवश्यक नाही.",
  },
  noRules: {
    en: "This scheme's eligibility rules haven't been reviewed yet, so they can't be checked here. Read 'Who can apply' instead.",
    hi: "इस योजना के पात्रता नियमों की अभी समीक्षा नहीं हुई है, इसलिए यहाँ जाँच नहीं हो सकती। 'कौन आवेदन कर सकता है' पढ़ें।",
    mr: "या योजनेचे पात्रता नियम अद्याप तपासलेले नाहीत, त्यामुळे येथे तपासता येत नाहीत. 'कोण अर्ज करू शकतो' वाचा.",
  },
  check: { en: "Check", hi: "जाँचें", mr: "तपासा" },
  notSure: { en: "Leave blank if you're not sure.", hi: "पता न हो तो खाली छोड़ें।", mr: "माहित नसल्यास रिकामे सोडा." },
  met: { en: "Matches", hi: "मेल खाता है", mr: "जुळते" },
  not_met: { en: "Doesn't match", hi: "मेल नहीं खाता", mr: "जुळत नाही" },
  missing: { en: "Not answered", hi: "उत्तर नहीं दिया", mr: "उत्तर दिले नाही" },
  invalid: { en: "Unclear answer", hi: "अस्पष्ट उत्तर", mr: "अस्पष्ट उत्तर" },
  error: {
    en: "Couldn't reach JanSahayak. Check your connection and try again.",
    hi: "JanSahayak से संपर्क नहीं हो सका। कनेक्शन जाँचें और फिर कोशिश करें।",
    mr: "JanSahayak शी संपर्क झाला नाही. कनेक्शन तपासा आणि पुन्हा प्रयत्न करा.",
  },
  language: { en: "Language", hi: "भाषा", mr: "भाषा" },
} satisfies Record<string, Record<Lang, string>>;

export type StringKey = keyof typeof STRINGS;
export const t = (key: StringKey, lang: Lang) => STRINGS[key][lang];

const FIELD_LABELS: Record<string, Record<Lang, string>> = {
  residence_state: { en: "State you live in", hi: "आप किस राज्य में रहते हैं", mr: "तुम्ही कोणत्या राज्यात राहता" },
  annual_income: { en: "Yearly family income (₹)", hi: "वार्षिक पारिवारिक आय (₹)", mr: "वार्षिक कौटुंबिक उत्पन्न (₹)" },
  age: { en: "Age (years)", hi: "आयु (वर्ष)", mr: "वय (वर्षे)" },
  category: { en: "Category", hi: "श्रेणी", mr: "प्रवर्ग" },
  education_level: { en: "Education level", hi: "शिक्षा स्तर", mr: "शिक्षणाची पातळी" },
  occupation: { en: "Occupation", hi: "व्यवसाय", mr: "व्यवसाय" },
  land_hectares: { en: "Land held (hectares)", hi: "कुल भूमि (हेक्टेयर)", mr: "एकूण जमीन (हेक्टर)" },
};

/** Fields with translated questions in the citizen form. Others work, but are asked in plain English in every language. */
export const KNOWN_FIELDS = Object.keys(FIELD_LABELS);

const OP_WORDS: Record<string, Record<Lang, string>> = {
  eq: { en: "is", hi: "है", mr: "आहे" },
  ne: { en: "is not", hi: "नहीं है", mr: "नाही" },
  lt: { en: "less than", hi: "से कम", mr: "पेक्षा कमी" },
  lte: { en: "at most", hi: "अधिकतम", mr: "जास्तीत जास्त" },
  gt: { en: "more than", hi: "से अधिक", mr: "पेक्षा जास्त" },
  gte: { en: "at least", hi: "कम से कम", mr: "किमान" },
  between: { en: "between", hi: "के बीच", mr: "दरम्यान" },
  in: { en: "one of", hi: "इनमें से एक", mr: "यापैकी एक" },
  not_in: { en: "not one of", hi: "इनमें से कोई नहीं", mr: "यापैकी नाही" },
};

const fmtValue = (v: unknown): string =>
  Array.isArray(v) ? v.map(fmtValue).join(", ") : typeof v === "number" ? v.toLocaleString("en-IN") : String(v);

/** "Annual family income: at most 2,50,000" from a reviewed rule condition. */
export function conditionText(c: { field: string; operator: string; value: unknown }, lang: Lang): string {
  const op = OP_WORDS[c.operator]?.[lang] ?? c.operator;
  const value = c.operator === "between" && Array.isArray(c.value) ? c.value.map(fmtValue).join(" – ") : fmtValue(c.value);
  return `${fieldLabel(c.field, lang)}: ${op} ${value}`;
}

export const fieldLabel = (field: string, lang: Lang) =>
  FIELD_LABELS[field]?.[lang] ?? field.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

export const LangContext = createContext<Lang>("en");
export const useLang = () => useContext(LangContext);
export const useT = () => {
  const lang = useLang();
  return (key: StringKey) => t(key, lang);
};
