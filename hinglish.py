"""
Hindi (Devanagari) -> Hinglish (Hindi written in Roman letters).
Used by auto_channel.py for captions and titles. Rule-based, free, works offline.
"""
import re
import unicodedata

# ------------------------------------------------ Hinglish (Hindi in Roman letters)
HINGLISH_PROMPT = ("Haan bhai, aaj hum ek mast video dekhenge. Ye bahut zabardast hai, "
                   "toh chalo shuru karte hain.")

_D = {  # most common Hindi words -> how people usually write them in Hinglish
    "है": "hai", "हैं": "hain", "था": "tha", "थी": "thi", "थे": "the", "हो": "ho", "हूँ": "hoon",
    "हूं": "hoon", "होगा": "hoga", "होगी": "hogi", "होता": "hota", "होती": "hoti", "होते": "hote",
    "हुआ": "hua", "हुई": "hui", "हुए": "hue", "का": "ka", "की": "ki", "के": "ke", "को": "ko",
    "से": "se", "में": "mein", "पर": "par", "और": "aur", "या": "ya", "कि": "ki", "तो": "toh",
    "भी": "bhi", "ही": "hi", "नहीं": "nahi", "ना": "na", "न": "na", "मत": "mat", "मैं": "main",
    "मुझे": "mujhe", "मेरा": "mera", "मेरी": "meri", "मेरे": "mere", "हम": "hum", "हमें": "hamein",
    "हमारा": "hamara", "हमारी": "hamari", "तुम": "tum", "तुम्हें": "tumhe", "तुम्हारा": "tumhara",
    "तू": "tu", "तेरा": "tera", "तुझे": "tujhe", "आप": "aap", "आपका": "aapka", "आपकी": "aapki",
    "आपको": "aapko", "वो": "wo", "वह": "woh", "वे": "wo", "ये": "ye", "यह": "yeh", "उसे": "use",
    "उसका": "uska", "उसकी": "uski", "इसका": "iska", "इसकी": "iski", "इसे": "ise", "उन्हें": "unhe",
    "उनका": "unka", "इन": "in", "उन": "un", "इस": "is", "उस": "us", "अपना": "apna", "अपनी": "apni",
    "अपने": "apne", "क्या": "kya", "क्यों": "kyun", "कैसे": "kaise", "कब": "kab", "कहाँ": "kahan",
    "कहां": "kahan", "कौन": "kaun", "कितना": "kitna", "कितने": "kitne", "कितनी": "kitni",
    "कुछ": "kuch", "कोई": "koi", "सब": "sab", "सबसे": "sabse", "बहुत": "bahut", "बस": "bas",
    "अब": "ab", "जब": "jab", "तब": "tab", "फिर": "phir", "लेकिन": "lekin", "मगर": "magar",
    "अगर": "agar", "जो": "jo", "जैसे": "jaise", "तक": "tak", "साथ": "saath", "लिए": "liye",
    "इसलिए": "isliye", "क्योंकि": "kyunki", "सिर्फ": "sirf", "बिल्कुल": "bilkul", "हाँ": "haan",
    "हां": "haan", "जी": "ji", "अरे": "arre", "यार": "yaar", "भाई": "bhai", "दोस्त": "dost",
    "ठीक": "theek", "अच्छा": "accha", "अच्छी": "acchi", "अच्छे": "acche", "सही": "sahi",
    "गलत": "galat", "बात": "baat", "काम": "kaam", "लोग": "log", "एक": "ek", "दो": "do",
    "तीन": "teen", "चार": "chaar", "पाँच": "paanch", "पांच": "paanch", "सात": "saat", "आठ": "aath",
    "नौ": "nau", "दस": "das", "सौ": "sau", "हज़ार": "hazaar", "हजार": "hazaar", "लाख": "lakh",
    "करोड़": "crore", "कर": "kar", "करो": "karo", "करना": "karna", "करता": "karta", "करते": "karte",
    "करती": "karti", "किया": "kiya", "रहा": "raha", "रहे": "rahe", "रही": "rahi", "गया": "gaya",
    "गए": "gaye", "गई": "gayi", "जा": "ja", "जाना": "jaana", "जाता": "jaata", "जाते": "jaate",
    "आना": "aana", "आया": "aaya", "आई": "aayi", "आए": "aaye", "दिन": "din", "रात": "raat",
    "समय": "samay", "पैसा": "paisa", "पैसे": "paise", "गाड़ी": "gaadi", "घर": "ghar",
    "देखो": "dekho", "देख": "dekh", "देखा": "dekha", "सुनो": "suno", "बोला": "bola", "बोलो": "bolo",
    "चलो": "chalo", "चल": "chal", "मतलब": "matlab", "वाला": "wala", "वाली": "wali", "वाले": "wale",
    "सकता": "sakta", "सकते": "sakte", "सकती": "sakti", "चाहिए": "chahiye", "मिला": "mila",
    "लिया": "liya", "दिया": "diya", "पता": "pata", "बताओ": "batao", "समझ": "samajh", "सच": "sach",
    "झूठ": "jhooth", "गलती": "galti", "ज़्यादा": "zyada", "ज्यादा": "zyada", "थोड़ा": "thoda",
    "पहले": "pehle", "बाद": "baad", "आज": "aaj", "कल": "kal", "अभी": "abhi", "हमेशा": "hamesha",
    "कभी": "kabhi", "बिना": "bina", "वाह": "wah", "ओके": "okay", "दुनिया": "duniya",
    "ज़िंदगी": "zindagi", "जिंदगी": "zindagi", "प्यार": "pyaar", "मज़ा": "maza", "मजा": "maza",
    "मस्त": "mast", "कमाल": "kamaal", "जबरदस्त": "zabardast", "ज़बरदस्त": "zabardast",
    "कार": "car", "मोबाइल": "mobile", "वीडियो": "video", "चैनल": "channel", "लाइक": "like",
    "सब्सक्राइब": "subscribe", "शेयर": "share", "कमेंट": "comment", "फोन": "phone",
    "कंपनी": "company", "मैच": "match", "स्कूल": "school", "स्पीड": "speed", "इंजन": "engine",
    "इंडिया": "India", "पाकिस्तान": "Pakistan", "कैमरा": "camera", "गेम": "game",
    "गेमिंग": "gaming", "लाइव": "live", "ट्रेंड": "trend", "पॉडकास्ट": "podcast",
    "यूट्यूब": "YouTube", "इंटरनेट": "internet", "ऑनलाइन": "online", "प्लीज": "please",
    "प्लीज़": "please", "सॉरी": "sorry", "थैंक्स": "thanks", "हेलो": "hello",
    "फ्रेंड्स": "friends", "बाइक": "bike", "कैश": "cash", "बैंक": "bank", "टाइम": "time",
    "लाइफ": "life", "रेस": "race", "बॉस": "boss", "सुपर": "super", "लेवल": "level",
    "स्टोरी": "story", "न्यूज़": "news", "न्यूज": "news", "मैसेज": "message", "कॉल": "call",
    "ऐप": "app", "प्रोजेक्ट": "project", "बिज़नेस": "business", "बिजनेस": "business",
    "मार्केट": "market", "प्राइस": "price", "सेलेब्रिटी": "celebrity", "रिएक्शन": "reaction",
    "रिव्यू": "review", "टेस्ट": "test", "ड्राइव": "drive", "लॉन्च": "launch", "फीचर": "feature",
}
_DICT = {unicodedata.normalize("NFC", k): v for k, v in _D.items()}

_CONS = {"क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng", "च": "ch", "छ": "chh", "ज": "j",
         "झ": "jh", "ञ": "ny", "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t",
         "थ": "th", "द": "d", "ध": "dh", "न": "n", "प": "p", "फ": "ph", "ब": "b", "भ": "bh",
         "म": "m", "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh", "ष": "sh", "स": "s",
         "ह": "h", "ळ": "l"}
_NUKTA = {"क": "q", "ख": "kh", "ग": "g", "ज": "z", "ड": "r", "ढ": "rh", "फ": "f"}
_MATRA = {"ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "ृ": "ri", "े": "e", "ै": "ai",
          "ो": "o", "ौ": "au", "ॅ": "e", "ॉ": "o"}
_INDEP = {"अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo", "ऋ": "ri", "ए": "e",
          "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o"}
_DIGITS = {ord(c): str(i) for i, c in enumerate("०१२३४५६७८९")}


def _roman_word(w):
    """Rule-based Devanagari -> Roman for one word (drops Hindi's silent 'a' sounds)."""
    w = unicodedata.normalize("NFC", w).translate(_DIGITS)
    units, i = [], 0                       # unit = [consonant, vowel, suffix]; vowel None = inherent 'a'
    while i < len(w):
        ch = w[i]
        if ch in _CONS:
            c = _CONS[ch]
            i += 1
            if i < len(w) and w[i] == "़":
                c = _NUKTA.get(ch, c)
                i += 1
            vow = None
            if i < len(w) and w[i] == "्":
                vow = ""
                i += 1
            elif i < len(w) and w[i] in _MATRA:
                vow = _MATRA[w[i]]
                i += 1
            units.append([c, vow, ""])
        elif ch in _INDEP:
            units.append(["", _INDEP[ch], ""])
            i += 1
        elif ch in "ंँ":
            if units:
                nxt = w[i + 1] if i + 1 < len(w) else ""
                units[-1][2] += "m" if nxt and nxt in "पफबभम" else "n"
            i += 1
        elif ch == "ः":
            if units:
                units[-1][2] += "h"
            i += 1
        elif ch in "़ऽ":
            i += 1
        else:
            units.append(["", ch, ""])
            i += 1
    n = len(units)
    dropped = set()
    if n and units[-1][1] is None and not units[-1][2]:
        dropped.add(n - 1)                 # final 'a' is silent
    for k in range(n - 2, 0, -1):          # silent 'a' inside words (jan-ta, kar-na)
        if units[k][1] is not None:
            continue
        prev_ok = units[k - 1][1] != "" and not (units[k - 1][1] is None and (k - 1) in dropped)
        nxt_ok = units[k + 1][1] != "" and not (units[k + 1][1] is None and (k + 1) in dropped)
        if prev_ok and nxt_ok:
            dropped.add(k)
    out = []
    for k, (c, v, suf) in enumerate(units):
        if v is None:
            vr = "" if k in dropped else "a"
        else:
            vr = v
            if k == n - 1 and not (c == "" and len(units) == 1):
                vr = {"aa": "a", "ee": "i", "oo": "u"}.get(v, v)
        out.append(c + vr + suf)
    return "".join(out).replace("chchh", "cchh")


def hinglish_token(tok):
    """Hindi word (Devanagari) -> Hinglish. Anything else is returned unchanged."""
    if not any("\u0900" <= ch <= "\u097f" for ch in tok):
        return tok
    tok = tok.replace("।", ".").replace("॥", ".")
    m = re.match(r"^([^\w\u0900-\u097f]*)(.*?)([^\w\u0900-\u097f]*)$", tok, re.S)
    pre, core, post = m.group(1), m.group(2), m.group(3)
    key = unicodedata.normalize("NFC", core)
    return pre + _DICT.get(key, _roman_word(core)) + post


def hinglish_text(text):
    return " ".join(hinglish_token(t) for t in text.split())
