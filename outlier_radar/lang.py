"""Language detection from video titles. No external libraries.

Works on a channel's recent titles: first by writing system (Cyrillic, Devanagari, CJK...),
then by Latin-script diacritics, then by common function words of each language.
"""
import re
from collections import Counter

NAMES = {
    "en": "English", "hi": "Hindi", "bn": "Bengali", "pa": "Punjabi", "gu": "Gujarati", "ta": "Tamil",
    "te": "Telugu", "kn": "Kannada", "ml": "Malayalam", "ur": "Urdu", "ar": "Arabic", "ku": "Kurdish",
    "fa": "Persian", "am": "Amharic", "th": "Thai", "vi": "Vietnamese", "id": "Indonesian/Malay",
    "tl": "Filipino", "sw": "Swahili", "ha": "Hausa", "af": "Afrikaans", "uz": "Uzbek", "tg": "Tajik",
    "ky": "Kyrgyz", "kk": "Kazakh", "ru": "Russian", "uk": "Ukrainian", "be": "Belarusian", "bg": "Bulgarian",
    "sr": "Serbian", "mk": "Macedonian", "ro": "Romanian", "tr": "Turkish", "az": "Azerbaijani", "fr": "French",
    "zh": "Chinese", "ja": "Japanese", "ko": "Korean", "es": "Spanish", "pt": "Portuguese", "de": "German",
    "it": "Italian", "pl": "Polish", "nl": "Dutch", "no": "Norwegian", "sv": "Swedish", "da": "Danish",
    "fi": "Finnish", "is": "Icelandic", "cs": "Czech", "sk": "Slovak", "sl": "Slovenian", "hr": "Croatian",
    "hu": "Hungarian", "et": "Estonian", "lv": "Latvian", "lt": "Lithuanian", "he": "Hebrew", "el": "Greek",
    "?": "Unknown",
}

SCRIPTS = [
    ("hi", r"[ऀ-ॿ]"), ("bn", r"[ঀ-৿]"), ("pa", r"[਀-੿]"),
    ("gu", r"[઀-૿]"), ("ta", r"[஀-௿]"), ("te", r"[ఀ-౿]"),
    ("kn", r"[ಀ-೿]"), ("ml", r"[ഀ-ൿ]"), ("th", r"[฀-๿]"),
    ("am", r"[ሀ-፿]"), ("ARAB", r"[؀-ۿݐ-ݿ]"), ("CYR", r"[Ѐ-ӿ]"),
    ("he", r"[֐-׿]"), ("el", r"[Ͱ-Ͽ]"), ("ko", r"[가-힯]"),
    ("ja", r"[぀-ヿ]"), ("zh", r"[一-鿿]"),
]

W = lambda s: set(s.split())
STOP = {
    "en": W("the and of to in is you how what why this for with my it on are was from your best new every most does can all when ever will i just do it's that we they be not ultimate"),
    "id": W("yang dan di ini itu cara dengan untuk tidak ada dari ke aku kamu bikin sudah apa bisa jadi banget mau paling gak ga sekarang pakai gratis kenapa terbaru lagi juga sangat kita anda"),
    "tl": W("ang mga ng sa si ni mo ito hindi ba po kay lang naman talaga paano bakit kami tayo"),
    "sw": W("ya wa kwa za katika hii huu kama sana leo habari mpya watu nini huyu"),
    "hi": W("hai hain kya kaise ki ka ke aur mein nahi ko se wala wali bhi karo ek yeh ye woh kahani sach kyu kyun hota raha gaya apne bahut"),
    "uz": W("va uchun bilan haqida qanday nima yangi eng ham bu"),
    "af": W("die en van het nie ons vir met jy hoe wat"),
    "ha": W("da ta ba ne ce yadda wannan kuma cikin"),
    "sr": W("je i u na se da za od kako šta sta ne su sam"),
    "es": W("el la de que en y los las por con para una un cómo qué es del más lo mi"),
    "pt": W("o a de que e do da em um uma para com não os como mais você é no na"),
    "fr": W("le la les de des et un une du en est pour que qui dans avec pas comment sur ce"),
    "de": W("der die das und ist nicht ein eine mit wie ich zu von auf für"),
    "it": W("il di che e la un una per non con come sono del della"),
    "pl": W("i w na nie z się to do jak co jest że"),
    "nl": W("de het een en van is niet op met voor hoe wat"),
    "ro": W("si și la de in în cu pe care nu ce sa să mai din un o pentru au este cum am fost noi lui"),
    "sv": W("och att det som en är på för med inte jag av till har om vad hur"),
    "da": W("og at det som en er på for med ikke jeg af til har om hvad hvordan"),
    "no": W("og at det som en er på for med ikke jeg av til har om hva hvordan"),
    "fi": W("ja on ei se että kun mitä miten tämä oli kuin"),
    "cs": W("a je se na v že to jak co není jsem pro"),
    "sk": W("a je sa na v že to ako čo nie som pre"),
    "hu": W("a az és hogy nem egy van meg ez mit hogyan"),
    "et": W("ja on ei see et kui mis kuidas"),
    "lv": W("un ir ar no uz kā kas par nav"),
    "lt": W("ir yra kad su ne kaip kas"),
}
STOP["tl"] |= W("isa muling ina kanyang niya sila ako ikaw anong")


def detect(titles, name=""):
    text = " ".join(titles) if titles else name
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return "?"
    n = len(letters)
    # 1) non-Latin scripts: 15% of letters is enough
    best, best_n = None, 0
    for code, rx in SCRIPTS:
        k = len(re.findall(rx, text))
        if k > best_n:
            best, best_n = code, k
    if best and best_n / n >= 0.15:
        if best == "ARAB":
            if re.search(r"[ێۆڵڕ]", text):
                return "ku"
            if re.search(r"[ےٹڈڑںھ]", text):
                return "ur"
            if re.search(r"[پچژگ]", text) and not re.search(r"[ةى]", text):
                return "fa"
            return "ar"
        if best == "CYR":
            if re.search(r"[әғқңөұүһ]", text) and re.search(r"[әұқ]", text):
                return "kk"
            if re.search(r"[ӣӯҳҷ]", text):
                return "tg"
            if re.search(r"[ңөү]", text):
                return "ky"
            if re.search(r"[ђјљњћџ]", text):
                return "sr"
            if re.search(r"[ѓќѕ]", text):
                return "mk"
            if re.search(r"[ў]", text):
                return "be"
            if re.search(r"[іїєґ]", text):
                return "uk"
            if len(re.findall(r"ъ", text)) > 3 and not re.search(r"[ыэё]", text):
                return "bg"
            return "ru"
        if best == "zh" and re.search(r"[぀-ヿ]", text):
            return "ja"
        return best
    # 2) Latin script: distinctive letters
    low = text.lower()
    if len(re.findall(r"[ơưđạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", low)) >= 3:
        return "vi"
    if re.search(r"ə", low):
        return "az"
    if len(re.findall(r"[ğış]", low)) >= 3:
        return "tr"
    if len(re.findall(r"[șțş]", low)) >= 2 and len(re.findall(r"[ăâî]", low)) >= 2:
        return "ro"
    if re.search(r"[oʻg]['ʻ‘’]", low) and len(re.findall(r"\b[og]['ʻ‘’]", low)) >= 2:
        return "uz"
    # 3) Latin script: function words
    toks = re.findall(r"[a-zà-ÿčćđšžọẹṣăâîșțşěřůőűāēīūļņķģąęėįųå']+", low)
    if not toks:
        return "?"
    toks = [t for t in toks if len(t) > 1 and t not in ("no", "na", "do", "da", "de", "en", "is", "in", "on", "to")] or toks
    cnt = Counter(toks)
    scores = {lang: sum(cnt[w] for w in ws) / len(toks) for lang, ws in STOP.items()}
    if len(re.findall(r"[čćđšž]", low)) >= 3:
        scores["sr"] += 0.1
    if re.search(r"[øæ]", low):
        scores["da"] += 0.03; scores["no"] += 0.03
    if re.search(r"å", low) and re.search(r"[äö]", low):
        scores["sv"] += 0.05
    if re.search(r"[őű]", low):
        scores["hu"] += 0.1
    if re.search(r"[ěřů]", low):
        scores["cs"] += 0.1
    if re.search(r"[āēīūļņķģ]", low):
        scores["lv"] += 0.1
    if re.search(r"[ąęėįųū]", low):
        scores["lt"] += 0.1
    lang = max(scores, key=scores.get)
    if scores[lang] < 0.04:
        return "en" if scores["en"] > 0 else "?"
    # fewer than 3 distinct function words is too weak a signal: assume English
    if lang != "en" and len({w for w in cnt if w in STOP[lang]}) < 3 and scores["en"] > 0:
        return "en"
    # English wins a close call (titles often mix in English words)
    if lang != "en" and scores["en"] >= scores[lang] * 0.8:
        return "en"
    if lang == "sr" and re.search(r"\b(što|tko|gdje|hrvat\w*)\b", low):
        return "hr"
    return lang


def normalize(code):
    """YouTube's defaultAudioLanguage ('en-US', 'pt-BR', 'zh-Hans') -> our two-letter code."""
    if not code:
        return None
    c = code.split("-")[0].lower()
    return {"iw": "he", "in": "id", "fil": "tl", "nb": "no", "nn": "no", "ms": "id"}.get(c, c)
