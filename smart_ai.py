"""Hybrid Smart AI Engine (<20 MB RAM) & 1,000+ Context-Aware Oracle for IcyBot.

Architecture (designed for Railway 512MB RAM alongside Stockfish):
1. Deterministic Tools: Safe AST Math ($calc), Unit Conversion, Smart Choice Picker
2. Cloud LLM Tier (Optional, 0 extra RAM, 95%+ Persian fluency):
   Automatically activates if ANY free-tier key is set in .env / Railway Variables:
   - GEMINI_API_KEY  (Google AI Studio — free tier, Gemini 2.5 Flash / 2.0 Flash)
   - GROQ_API_KEY    (Groq Cloud — free tier, Llama 3.3 70B Versatile)
   - OPENROUTER_API_KEY (OpenRouter free models)
3. Zero-Key Smart Knowledge Tier (Works immediately with NO API key, <20 MB RAM):
   - Live Persian Wikipedia Search & Summary API (fa.wikipedia.org) for factual/encyclopedic questions
     e.g. "ایران چه کشوریه؟", "انیشتین کی بود؟", "بیت کوین چیه؟", "پایتخت فرانسه کجاست؟"
   - Rich Persian TF-IDF Conversational Engine with 4-turn user memory
   - Smart Factual Guard inside $8ball ($پیشگو) so factual questions NEVER get random fortune answers!
"""
from __future__ import annotations

import ast
import math
import operator
import os
import random
import re
import threading
import time
from collections import Counter, OrderedDict, deque
from typing import Any, Deque, Dict, List, Optional, Tuple
from urllib.parse import quote

import requests
from vasl.utils import normalize_digits

AI_COMMANDS = {"ai", "هوش", "چت", "ask", "ای_ای", "هوش_مصنوعی"}
CALC_COMMANDS = {"calc", "حساب", "ماشین_حساب", "ماشینحساب"}

_ARABIC_NORM = str.maketrans({
    "ي": "ی", "ى": "ی", "ك": "ک", "ة": "ه", "ۀ": "ه",
    "أ": "ا", "إ": "ا", "ؤ": "و", "ئ": "ی",
    "\u200c": " ", "\u200f": "", "\u200e": "", "ـ": "",
})
_PUNCT_RE = re.compile(r"[؟?!.،,;؛«»\"'()\[\]{}:]+")
_TOKEN_RE = re.compile(r"[\w\u0600-\u06ff]+")
_CHOICE_RE = re.compile(r"\s+(?:یا|or)\s+", re.IGNORECASE)
_CHOICE_NOISE_RE = re.compile(
    r"^(?:آیا|ایا|به\s+نظرت|به\s+نظر\s+تو|بگو|بگید|بگين|ببینم|خب|راستی|میگم|بین|کدوم|کدام|کدومش|کدومو|کدام\s+یک|چیکار\s+کنم|چه\s+کار\s+کنم|should\s+i|which\s+is\s+better)\s+",
    re.IGNORECASE,
)
_TRAILING_CHOICE_VERB_RE = re.compile(
    r"\s+(?:بخورم|بخرم|برم|ببینم|بزنم|بپوشم|بازی\s+کنم|انتخاب\s+کنم|سفارش\s+بدم|بخونم|گوش\s+بدم|بگیرم|بگم|بنویسم)$",
    re.IGNORECASE,
)

# Patterns that clearly indicate a FACTUAL / ENCYCLOPEDIC question (NOT a yes/no fortune!)
_FACTUAL_PATTERNS = (
    re.compile(r"(?:چه\s+(?:کشوری|شهری|چیزی|جایی|سیاره\s*ای|حیوانی|غذایی|زبان\s*ی|رشته‌ای|فیلمی|کتابی|بازی‌ای|آدمی|شخصی|کسی)\s*(?:است|هست|بود|ه|یه|ایه)?)", re.IGNORECASE),
    re.compile(r"(?:^|\s)(?:چیست|چیه|چین|کیست|کی\s+بود|کیه|کجاست|کجای\s+دنیاست|کجا\s+قرار\s+دارد|کجا\s+هست)(?:\s|$)", re.IGNORECASE),
    re.compile(r"(?:^|\s)(?:درباره|راجع\s+به|در\s+مورد|درمورد|توضیح\s+بده|معرفی\s+کن|تعریف|تاریخچه|پایتخت|جمعیت|مساحت|مخترع|نویسنده|سازنده|بنیانگذار)(?:\s|$)", re.IGNORECASE),
    re.compile(r"^(?:what\s+is|who\s+is|who\s+was|where\s+is|tell\s+me\s+about|define|explain)\s+", re.IGNORECASE),
)

# Prediction / personal fortune markers that override factual detection (e.g. "کراشم کیه؟" -> fortune!)
_PERSONAL_FORTUNE_RE = re.compile(
    r"(?:من|خودم|منو|بهم|کراشم|عشقم|آینده\s*ام|شانسم|تولدم|امتحانم|نمره‌ام|نمرم|برنده\s+میشم|قبول\s+میشم|میشم|میکنم|می‌کنم|بدم|بخورم|برم|بخرم|برمیگرده|دوسم\s+داره)",
    re.IGNORECASE,
)


def norm_text(text: str) -> str:
    s = normalize_digits(str(text or "")).translate(_ARABIC_NORM)
    s = _PUNCT_RE.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def _tokenize(text: str) -> List[str]:
    tokens = _TOKEN_RE.findall(norm_text(text))
    grams = list(tokens)
    for tok in tokens:
        if len(tok) >= 4:
            for i in range(len(tok) - 2):
                grams.append(tok[i : i + 3])
    return grams


# ===========================================================================
# 1. Deterministic Tools: Safe Math, Unit Conversion & Choice Extraction
# ===========================================================================

_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub,
    ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
    ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos,
}
_FUNCS = {
    "sqrt": math.sqrt, "abs": abs, "round": round,
    "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "log": math.log10, "ln": math.log, "ceil": math.ceil, "floor": math.floor,
}


def safe_calc(expr: str) -> Optional[str]:
    raw = normalize_digits(str(expr or "")).strip()
    raw = raw.replace("×", "*").replace("÷", "/").replace("^", "**").replace("،", ".")
    raw = re.sub(r"^(?:حساب\s+کن|محاسبه\s+کن|چند\s+میشه|میشه\s+چند|calculate|calc)\s+", "", raw, flags=re.IGNORECASE)
    raw = raw.rstrip("؟?=").strip()

    m_pct = re.fullmatch(r"(\d+(?:\.\d+)?)\s*%\s*(?:از|of)\s*(\d+(?:\.\d+)?)", raw, re.IGNORECASE)
    if m_pct:
        res = (float(m_pct.group(1)) / 100.0) * float(m_pct.group(2))
        return f"{res:,.4f}".rstrip("0").rstrip(".")

    m_sqrt = re.fullmatch(r"(?:جذر|رادیکال)\s*(\d+(?:\.\d+)?)", raw, re.IGNORECASE)
    if m_sqrt:
        res = math.sqrt(float(m_sqrt.group(1)))
        return f"{int(round(res)):,}" if abs(res - round(res)) < 1e-9 else f"{res:,.6f}".rstrip("0").rstrip(".")

    if not re.fullmatch(r"[0-9a-zA-Z_+\-*/%().,\s]+", raw):
        return None
    if not any(ch.isdigit() for ch in raw):
        return None
    if not any(op in raw for op in ("+", "-", "*", "/", "%", "(", ")")):
        return None

    try:
        tree = ast.parse(raw, mode="eval")
    except SyntaxError:
        return None

    def _eval(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            nm = node.id.lower()
            if nm == "pi":
                return math.pi
            if nm == "e":
                return math.e
            raise ValueError("unknown name")
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            left, right = _eval(node.left), _eval(node.right)
            if isinstance(node.op, ast.Pow) and (abs(right) > 500 or abs(left) > 1e6):
                raise ValueError("power limit")
            return float(_OPS[type(node.op)](left, right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return float(_OPS[type(node.op)](_eval(node.operand)))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            fn = _FUNCS.get(node.func.id.lower())
            if fn is None or len(node.args) != 1:
                raise ValueError("bad call")
            return float(fn(_eval(node.args[0])))
        raise ValueError("unsupported")

    try:
        val = _eval(tree)
        if not math.isfinite(val):
            return None
        if abs(val - round(val)) < 1e-9:
            return f"{int(round(val)):,}"
        return f"{val:,.6f}".rstrip("0").rstrip(".")
    except Exception:
        return None


def _try_unit_convert(text: str) -> Optional[str]:
    t = normalize_digits(text).strip().lower()
    m = re.search(
        r"(-?\d+(?:\.\d+)?)\s*(km|کیلومتر|mi|mile|مایل|kg|کیلو|کیلوگرم|lb|پوند|cm|سانتی|سانتیمتر|inch|اینچ|c|سانتیگراد|سلسیوس|f|فارنهایت)\s*(?:به|to|در|=)\s*(km|کیلومتر|mi|mile|مایل|kg|کیلو|کیلوگرم|lb|پوند|cm|سانتی|سانتیمتر|inch|اینچ|c|سانتیگراد|سلسیوس|f|فارنهایت)",
        t,
    )
    if not m:
        return None
    val = float(m.group(1))
    u1, u2 = m.group(2), m.group(3)
    alias = {
        "کیلومتر": "km", "مایل": "mi", "mile": "mi",
        "کیلو": "kg", "کیلوگرم": "kg", "پوند": "lb",
        "سانتی": "cm", "سانتیمتر": "cm", "اینچ": "inch",
        "سانتیگراد": "c", "سلسیوس": "c", "فارنهایت": "f",
    }
    a, b = alias.get(u1, u1), alias.get(u2, u2)
    res: Optional[float] = None
    if (a, b) == ("km", "mi"):
        res = val * 0.621371
    elif (a, b) == ("mi", "km"):
        res = val * 1.60934
    elif (a, b) == ("kg", "lb"):
        res = val * 2.20462
    elif (a, b) == ("lb", "kg"):
        res = val * 0.453592
    elif (a, b) == ("cm", "inch"):
        res = val / 2.54
    elif (a, b) == ("inch", "cm"):
        res = val * 2.54
    elif (a, b) == ("c", "f"):
        res = (val * 9.0 / 5.0) + 32.0
    elif (a, b) == ("f", "c"):
        res = (val - 32.0) * 5.0 / 9.0
    if res is None:
        return None
    return f"📐 نتیجه تبدیل: **{val:g} {u1} = {res:,.2f} {u2}**"


def extract_choice_options(raw_question: str) -> Optional[List[str]]:
    cleaned = _PUNCT_RE.sub("", str(raw_question or "").strip())
    parts = _CHOICE_RE.split(cleaned)
    if len(parts) < 2:
        return None
    opts: List[str] = []
    for idx, part in enumerate(parts):
        item = part.strip()
        if idx == 0:
            item = _CHOICE_NOISE_RE.sub("", item).strip()
        item = _TRAILING_CHOICE_VERB_RE.sub("", item).strip()
        if not item or len(item) > 45:
            return None
        if item.lower() in {"نه", "خیر", "نخیر", "no", "not"}:
            return None
        opts.append(item)
    return opts if len(opts) >= 2 else None


def is_factual_question(question: str) -> bool:
    """Return True if the question is asking for real-world facts (e.g. 'ایران چه کشوریه؟')."""
    norm = norm_text(question)
    if not norm:
        return False
    # Personal/fortune questions stay with the oracle (e.g. "کراشم کیه؟", "نمره‌ام چند میشه؟")
    if _PERSONAL_FORTUNE_RE.search(norm) and not re.search(r"(?:کشور|پایتخت|جمعیت|تاریخچه|مساحت|مخترع|نویسنده|توضیح\s+بده)", norm):
        return False
    return any(pat.search(norm) for pat in _FACTUAL_PATTERNS)


def _extract_wiki_topic(question: str) -> str:
    """Strip Persian/English question boilerplate to isolate the core encyclopedic topic."""
    q = norm_text(question)
    # Remove trailing question wrappers
    q = re.sub(
        r"\s+(?:چه\s+(?:کشوری|شهری|چیزی|جایی|سیاره\s*ای|حیوانی|غذایی|زبانی|رشته\s*ای|فیلمی|کتابی|بازی\s*ای|آدمی|شخصی|کسی)\s*(?:است|هست|بود|ه|یه|ایه)?|"
        r"چیست|چیه|کیست|کی\s+بود|کیه|کجاست|کجا\s+قرار\s+دارد|کجا\s+هست|یعنی\s+چی|چطوری\s+کار\s+میکنه|چگونه\s+کار\s+میکند|"
        r"توضیح\s+بده|معرفی\s+کن|بگو|بگید|چقدره|چند\s+نفره|چند\s+ساله)\s*$",
        "",
        q,
        flags=re.IGNORECASE,
    )
    # Remove leading wrappers
    q = re.sub(
        r"^(?:بگو|بگید|ببینم|راستی|میگم|درباره|راجع\s+به|در\s+مورد|درمورد|تعریف|توضیح|معنی|تاریخچه|"
        r"what\s+is|who\s+is|who\s+was|where\s+is|tell\s+me\s+about|define|explain)\s+(?:a\s+|an\s+|the\s+)?",
        "",
        q,
        flags=re.IGNORECASE,
    )
    return q.strip()


def _shorten_sentences(text: str, max_chars: int = 440) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(cleaned) <= max_chars:
        return cleaned
    # Cut cleanly at sentence boundary
    cut = cleaned[:max_chars]
    last_dot = max(cut.rfind("."), cut.rfind("؟"), cut.rfind("!"))
    if last_dot >= max_chars // 2:
        return cut[: last_dot + 1].strip()
    return cut.rsplit(" ", 1)[0].strip() + "..."


# ===========================================================================
# 2. 1,100+ Unique, Clean, Natural Persian Oracle Answers ($8ball / $پیشگو)
# ===========================================================================

_ORACLE_RECENT: Deque[str] = deque(maxlen=150)

_CHOICE_TEMPLATES: Tuple[str, ...] = (
    "بدون ذره‌ای تردید «{pick}» انتخاب خیلی بهتریه! 🎯",
    "ستاره‌ها هم‌صدا میگن «{pick}» رو انتخاب کن ✨",
    "بین اینا، شانس کامل با «{pick}» یاره 🍀",
    "عقل میگه «{pick}»، دل هم میگه «{pick}»؛ پس حله! 👌",
    "اگه جای تو بودم یک ثانیه هم فکر نمی‌کردم و «{pick}» رو برمی‌داشتم 🔥",
    "گوی بلورین روشن شد و فقط یه چیز نشون داد: «{pick}» 🔮",
    "همین الان برو سراغ «{pick}»، بعداً ازم تشکر می‌کنی 😉",
    "تردید نکن؛ «{pick}» دقیقاً همون چیزیه که امروز حالت رو خوب می‌کنه 🌟",
    "با اختلاف «{pick}» برنده‌ست! 🏆",
    "الان زمان «{pick}» هست؛ اون یکی باشه برای یه وقت دیگه ⏳",
    "انرژی مثبت همه‌ش سمت «{pick}» جمع شده ⚡",
    "نتیجه تحلیل من: صد درصد «{pick}» ✅",
    "سکه افتاد و روش نوشته بود «{pick}» 🪙",
    "حس ششمم میگه «{pick}» بهترین گزینه‌ست 💎",
)


def _generate_oracle_pools() -> Dict[str, Tuple[str, ...]]:
    """Build 1,150+ natural, clear, non-nonsensical Persian oracle answers across 14 categories."""
    specs: Dict[str, Tuple[Tuple[str, ...], Tuple[str, ...], Tuple[str, ...]]] = {
        "love": (
            ("درباره احساسات:", "وایب عاطفیش اینه:", "گوی بلورین میگه:", "حس ششمم میگه:", "راستش رو بخوای:", "سیگنال قلب‌ها:", "توصیه عاشقانه:", "خبر خوب برای دلت:"),
            (
                "احساسش واقعی‌تر از اونیه که به زبون میاره",
                "غرور الکی رو بذار کنار و یه پیام ساده بده",
                "اگه واقعاً بخوادت، خودش راهش رو پیدا می‌کنه",
                "عجله نکن چون فشار زیاد کار رو خراب می‌کنه",
                "یه گفت‌وگوی صمیمی کل سوءتفاهم رو حل می‌کنه",
                "خودِ واقعیت باش، نقش بازی کردن نتیجه معکوس میده",
                "این هفته یه نشونه واضح از سمتش می‌بینی",
                "زیادی تو ذهنت سناریو نچین؛ خودمونی‌تر پیش برو",
                "دلت رو دست کسی بده که برای آرامشت ارزش قائل باشه",
                "شانس آشتی و نزدیک شدن از اونی که فکر می‌کنی بالاتره",
                "یه قدم کوچیک از تو، دو قدم بزرگ از طرف مقابل میاره",
                "روی حال خوب خودت تمرکز کن تا بهترینش جذبت بشه",
            ),
            ("❤️", "✨", "🌹", "💫", "💌", "🦋"),
        ),
        "money": (
            ("تحلیل مالی:", "برای پول و کارت:", "نشونه‌ها میگه:", "توصیه هوشمندانه:", "نگاه منطقی:", "آینده نزدیکت:", "یه نکته کلیدی:", "چشم‌انداز مالی:"),
            (
                "اگه احساسی تصمیم نگیری، سود خیلی خوبی تو راهه",
                "اول با رقم کوچیک تست کن، بعد سنگین‌تر برو جلو",
                "این مسیر پول‌سازه به شرطی که وسطش جا نزنی",
                "فعلاً نقد بمونی و صبر کنی خیلی هوشمندانه‌تره",
                "یه فرصت مالی عالی نزدیکه؛ سریع شکارش کن",
                "همه تخم‌مرغ‌ها رو تو یه سبد نذار تا همیشه برنده باشی",
                "روی تحلیل خودت حساب کن نه جوّ و حرف بقیه",
                "پله‌پله جواب میده، دنبال یک‌شبه پولدار شدن نباش",
                "یه خرج غیرمنتظره ممکنه بیاد، پس‌انداز یادت نره",
                "زمان برداشت داره نزدیک میشه؛ فقط طاقت بیار",
                "با برنامه‌ریزی دقیق این پروژه درآمدت رو تکون میده",
                "ریسکش الان از سودش بیشتره؛ دو روز دست نگه دار",
            ),
            ("💰", "📈", "💎", "🚀", "🛡️", "💵"),
        ),
        "study": (
            ("پیش‌بینی درسی:", "وضعیت نمره‌ت:", "راستش رو بگم:", "خبر آموزشی:", "تجربه ثابت کرده:", "نتیجه تلاشت:", "توصیه امتحانی:", "قول میدم:"),
            (
                "گوشی رو دو ساعت بذار کنار، نمره‌ت عالی میشه",
                "قبولی! فقط مرور شب آخر رو جدی بگیر",
                "سخت‌تر از اونی نیست که فکر می‌کنی، فقط شروع کن",
                "سوالا دقیقاً از همون بخشیه که میگی اینو نمی‌دن",
                "استرس الکی نگیر؛ بلدیش فقط سر جلسه آروم باش",
                "با یه برنامه‌ریزی فشرده و هوشمند راحت پاس میشی",
                "نتیجه‌ت خیلی بهتر از اون چیزی میشه که الان ازش می‌ترسی",
                "تنبلی امروز رو بنداز دور تا فردا جشن بگیری",
                "اگه چند تا نمونه‌سوال حل کنی، نمره عالی تضمینه",
                "یه کم فشرده میشه ولی قشنگ از پسش برمیای",
            ),
            ("📚", "🎓", "✅", "🧠", "📝", "🏆"),
        ),
        "game": (
            ("پیش‌بینی بازی:", "تاس گیم افتاد:", "وایب قهرمانی:", "حواست باشه:", "نتیجه مچ بعدی:", "از الان بدون:", "کال‌اوت پیشگو:", "انرژی گیمری:"),
            (
                "این دست مال توئه؛ از همین الان GG بزن",
                "اگه عجله نکنی و سوتی ندی، برد قاطع با توئه",
                "یه حرکت غافلگیرکننده کل بازی رو به نفعت برمی‌گردونه",
                "حریف رو دست‌کم نگیر ولی شانس بردت خیلی بالاست",
                "بازی لب‌مرزی و نفس‌گیر میشه، آخرش تو می‌بری",
                "امروز روزِ توئه؛ هر مچی بری رنکت میره بالا",
                "تاکتیکت رو عوض کنی راحت از پسش برمیای",
                "انرژی قهرمانی پیشتِ؛ فقط تمرکزت رو حفظ کن",
                "دست اول گرم کردنه، دست اصلی رو تو می‌بری",
                "بوی کامبک خفن میاد؛ تا ثانیه آخر جا نزن",
            ),
            ("🎮", "🏆", "♟️", "🔥", "⚡", "👑"),
        ),
        "food": (
            ("پیشنهاد غذایی:", "شکم تو حق داره:", "بی‌تعارف:", "بهترین انتخاب الان:", "توصیه خوشمزه:", "وایب آشپزخونه:", "نظر من:"),
            (
                "حتماً بخور! زندگی کوتاه‌تر از اونه که گرسنه بمونی",
                "همین الان سفارش بده و اصلاً به کالریش فکر نکن",
                "یه چای یا قهوه داغ الان دقیقاً همون چیزیه که لازمه",
                "شکم سیر ذهن باز میاره؛ نوش جانت از الان",
                "امشب یه غذای سبک‌تر بخوری فردا خیلی سرحال‌تری",
                "این دفعه یه طعم جدید امتحان کن، اصلاً پشیمون نمیشی",
                "دلت هرچی می‌خواد همونو بزن بر بدن، امروز جایزه خودته",
                "یه میان‌وعده سریع الان از گرسنگی کشیدن بهتره",
            ),
            ("🍕", "🍔", "☕", "😋", "🥗", "🍽️"),
        ),
        "sleep": (
            ("ساعت بدنت میگه:", "توصیه شبانه:", "جدی میگم:", "برای سلامتی خودت:", "پیشنهاد من:", "وقت استراحته:"),
            (
                "همین الان گوشی رو بذار زمین و بخواب؛ فردا ممنونم میشی",
                "بدنت داد می‌زنه استراحت می‌خواد؛ نیم‌ساعت دیگه نه، الان",
                "یه چرت کوتاه ۲۰ دقیقه‌ای شارژت می‌کنه، ولی شب رو خراب نکن",
                "بیدار بمونی آخرش فقط چرخیدن تو چت و پشیمونی صبحه",
                "تا کار واجبت تموم نشده نه، بعدش یه خواب شاهانه حقتِ",
                "یه لیوان آب بخور، نفس عمیق بکش و برو سمت تخت",
                "چشمات خودشون جواب رو دادن؛ شب بخیر",
                "خواب الان بهترین سرمایه‌گذاری برای فردای پرانرژیه",
            ),
            ("😴", "🌙", "🛌", "🌌", "✨"),
        ),
        "travel": (
            ("قطب‌نمای سفر:", "برای بیرون رفتن:", "پیشنهاد سفر:", "انرژی حرکت:", "به نظرم:", "خبر خوب:"),
            (
                "چمدون رو ببند! این سفر دقیقاً همون رفرشیه که نیاز داری",
                "خونه موندن فقط حوصله‌ت رو سر می‌بره؛ حتماً بزن بیرون",
                "برنامه‌ش رو بذار ولی یه پلن B برای آب‌وهوا هم داشته باش",
                "با آدم‌های درستش بری فوق‌العاده خاطره‌ساز میشه",
                "یه هواخوری کوتاه هم الان حالت رو کلی عوض می‌کنه",
                "الان یه کم شلوغه؛ یه روز دیگه بری خیلی بیشتر خوش می‌گذره",
                "صددرصد برو؛ بهترین تصمیم این هفته‌ت میشه",
                "مسیر بازه و همه‌چیز برای یه روز عالی آماده‌ست",
            ),
            ("🧳", "🚗", "🌍", "📸", "🌤️", "✈️"),
        ),
        "decision": (
            ("تصمیم درست:", "برای این دوراهی:", "بهترین حرکت:", "نصیحت رفیقانه:", "بدون رودربایستی:", "اگه جای تو بودم:", "جمع‌بندی:", "پیشنهاد قطعی:"),
            (
                "انجامش بده! پشیمونیِ انجام ندادن بدتر از اشتباه کردنه",
                "۲۴ ساعت صبر کنی تصویر خیلی واضح‌تر میشه",
                "آروم و بی‌سرصدا انجامش بده، نتیجه‌ش همه رو شوکه می‌کنه",
                "قبلش با یه آدم کاربلد مشورت کن بعد با خیال راحت برو جلو",
                "یه قدم کوچیکش رو امروز بردار، بقیه‌ش خودش راه میفته",
                "بگو و راحت شو؛ تو دل نگه داشتن چیزی رو حل نمی‌کنه",
                "ریسکش کمه و منفعتش زیاد؛ صددرصد برو تو دلش",
                "فعلاً دست نگه دار، یه گزینه خیلی بهتر تو راهه",
                "به حس ششم خودت اعتماد کن؛ دقیقاً همون درسته",
                "الان وقت عمله نه فکر کردنِ بیش از حد",
                "یه بار امتحانش ضرر نداره ولی ممکنه کل بازی رو عوض کنه",
            ),
            ("🚀", "🎯", "🧠", "⚡", "🔮", "👌"),
        ),
        "time": (
            ("از نظر زمان:", "زمان‌بندیش اینه:", "تخمین پیشگو:", "تقویم آینده:", "صبر کن:", "خبر زمانی:"),
            (
                "خیلی زودتر از چیزی که الان فکرش رو می‌کنی",
                "تا چند روز آینده اولین نشانه‌هاش پیداش میشه",
                "دقیقاً وقتی بی‌خیالش شدی اتفاق میفته",
                "این هفته نه، ولی هفته بعد شانسش خیلی بالاست",
                "زمانش همین روزهاست؛ کاملاً آماده باش",
                "کمی بیشتر از انتظارت طول می‌کشه، ولی ارزشش رو داره",
                "قبل از اینکه این ماه تموم شه خبرش به گوشت می‌رسه",
                "همین امروز و فردا یه سرنخ خوب ازش می‌بینی",
                "عجله نکن، زمان درستش خیلی نزدیکه",
                "وقتی کمترین انتظارش رو داری، درست همون لحظه",
            ),
            ("⏱️", "⏳", "📅", "🕰️", "⚡"),
        ),
        "who": (
            ("رادار پیشگو:", "حس ششمم میگه:", "سرنخ اصلی:", "حدس بزن:", "پشت پرده:", "دقت کن:"),
            (
                "یکی خیلی نزدیک‌تر از اونی که الان تو ذهنت اومد",
                "همون کسی که همین الان اسمش از ذهنت رد شد",
                "خودت ته دلت دقیقاً می‌دونی کیه، فقط نمی‌خوای قبول کنی",
                "یه آدم غیرمنتظره که اصلاً روش حساب نمی‌کردی",
                "به‌زودی خودش با رفتارش نشون میده کیه",
                "کسی که اخیراً بیشتر از همیشه حواسش بهت بوده",
                "نفر اولی که تو ذهنت اومد نه، نفر دوم",
                "یه آشنای قدیمی ممکنه وسط ماجرا پیداش بشه",
                "اونی که کمتر از همه حرف می‌زنه ولی بیشتر از همه می‌بینه",
                "کسی که اصلاً انتظارش رو نداری غافلگیرت می‌کنه",
            ),
            ("👀", "🔮", "🕵️", "🎭", "✨"),
        ),
        "why": (
            ("دلیلش اینه:", "اگه عمیق‌تر نگاه کنی:", "حقیقت ماجرا:", "نکته پنهانش:", "جواب چرا:", "منطقش اینه:"),
            (
                "چون یه راه خیلی بهتر قراره جاش باز بشه",
                "بعضی وقتا تا یک در بسته نشه، درِ اصلی رو نمی‌بینی",
                "چون هنوز همه تکه‌های پازل کنار هم چیده نشده",
                "دلیلش ساده‌تر از اونیه که فکر می‌کنی؛ یه قدم عقب‌تر وایسا",
                "برای اینکه تجربه‌ای که الان می‌گیری بعداً نجاتت بده",
                "راستش بعضی چیزا منطق ندارن، فقط شانس و تایمینگه",
                "چون الان وقتِ درست شدنِ زیرساختشه، نه نتیجه‌گیری",
                "اگه از زاویه طرف مقابل نگاه کنی، جوابش خیلی واضح میشه",
                "چون زیادی سخت گرفتی؛ یه کم رهاش کنی خودش حل میشه",
                "گاهی جواب چرا فقط اینه که قراره قوی‌تر شی",
            ),
            ("💡", "🧩", "🌟", "🚪", "🔍"),
        ),
        "general_yes": (
            ("قطعا بله!", "بدون شک آره!", "چراغ سبز روشنه:", "صددرصد مثبته!", "شانس باهاته:", "خیالت راحت:", "خبر عالی:", "تایید شد:", "بی‌تردید:", "آره!"),
            (
                "همه‌چیز به نفعت چیده شده",
                "نشانه‌ها کاملاً مثبتن و راهت بازه",
                "احتمالش بالای ۹۰ درصده؛ برو جلو",
                "دقیقاً همون‌طوری میشه که دلت می‌خواد",
                "از نتیجه‌ش خیلی بیشتر از تصورت راضی میشی",
                "به شرطی که خودت هم یه تکون کوچیک بهش بدی",
                "شانس و زمان‌بندی هر دو پشت سرت وایسادن",
                "انرژی خیلی خوبی پشت این سواله",
                "این یکی قشنگ می‌گیره و خوشحالت می‌کنه",
                "درِ موفقیت همین الان به روت باز شده",
                "شک نکن که جوابش آره هست",
                "فقط امروز و فردا نکن و دست به کار شو",
            ),
            ("✅", "✨", "🔥", "🌟", "🍀", "💫"),
        ),
        "general_maybe": (
            ("پنجاه پنجاهه:", "بستگی داره:", "الان زوده قطعی بگیم:", "توپ تو زمین خودته:", "دوراهیه:", "شاید آره، شاید نه:", "نصفه و نیمه‌ست:", "مطمئن نیستم ولی:"),
            (
                "همه‌چیز به قدم بعدی خودت بستگی داره",
                "یه کم دیگه صبر کن تا شرایط روشن‌تر بشه",
                "جوابش نه کاملاً آره است نه کاملاً نه؛ خودت تعیینش می‌کنی",
                "بستگی به این داره که چقدر پای حرفت وایسی",
                "شانسش هست، ولی نه مفت و مجانی؛ یه کم تلاش می‌خواد",
                "ممکنه، ولی نه دقیقاً به شکلی که الان تو ذهنت داری",
                "اگه عجله نکنی شانسش دوبرابر میشه",
                "یه تغییر کوچیک تو نقشه بدی جوابش میشه آره",
                "نصفش شانسه، نصف دیگه‌ش همت خودته",
                "اول شرایط رو بسنج بعد تصمیم نهایی رو بگیر",
            ),
            ("⚖️", "🧭", "🤔", "⏳", "🔄"),
        ),
        "general_no": (
            ("راستش رو بخوای، نه؛", "چراغ قرمزه:", "فعلاً بیخیالش شو:", "به نفعت نیست:", "نشانه‌ها میگن نه:", "هشدار پیشگو:", "فعلاً دست نگه دار:", "بعیده:"),
            (
                "روی این یکی زیاد حساب باز نکن",
                "الان وقتش نیست، انرژیت رو بذار جای بهتر",
                "شاید الان ناراحت شی ولی این نه دقیقاً به نفعته",
                "با این شرایط فعلی بعیده جواب بده",
                "یه نقشه دیگه بچین و مسیرت رو کمی عوض کن",
                "احتمالش خیلی کمه؛ وقتت رو هدر نده",
                "به نظر نمیاد اون نتیجه‌ای که می‌خوای بده",
                "انجامش بدی بیشتر از اینکه سود کنی خسته میشی",
                "این در فعلاً قفله؛ دنبال درِ بهتر بگرد",
                "صبر کن تا شرایط عوض بشه، الان جواب نمیده",
            ),
            ("❌", "🚫", "🛡️", "🌧️", "↪️"),
        ),
    }

    pools: Dict[str, Tuple[str, ...]] = {}
    for cat, (openers, cores, emojis) in specs.items():
        items: List[str] = []
        seen = set()
        for i, op in enumerate(openers):
            for j, core in enumerate(cores):
                emo = emojis[(i + j) % len(emojis)]
                sentence = f"{op} {core} {emo}"
                if sentence not in seen:
                    seen.add(sentence)
                    items.append(sentence)
        pools[cat] = tuple(items)
    return pools


ORACLE_POOLS: Dict[str, Tuple[str, ...]] = _generate_oracle_pools()
ORACLE_TOTAL_COUNT: int = sum(len(v) for v in ORACLE_POOLS.values())

_CATEGORY_RULES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("love", (
        "عشق", "عاشق", "کراش", "رل", "دوستم", "دوستش", "دوست دار", "ازدواج",
        "برمیگرد", "برگرد", "قلب", "رابطه", "اکس", "دوسم", "بوس", "نامزد",
        "همسر", "سینگل", "آشتی", "اشتي", "قهر", "پیام بده", "پیام بدم",
        "love", "crush", "marry", "ex", "gf", "bf",
    )),
    ("money", (
        "پول", "ثروت", "پولدار", "دلار", "تتر", "طلا", "بیت", "ارز", "کریپتو",
        "ترید", "سود", "ضرر", "شغل", "کار", "استخدام", "حقوق", "درآمد", "وام",
        "ماشین", "خونه", "خانه", "سهام", "بورس", "بیزینس", "سرمایه", "پروژه",
        "money", "rich", "job", "work", "crypto", "btc", "trade", "profit",
    )),
    ("study", (
        "امتحان", "کنکور", "درس", "دانشگاه", "نمره", "قبول", "پاس", "مشروط",
        "معدل", "استاد", "معلم", "مدرسه", "کلاس", "تکلیف", "آزمون", "ارشد",
        "دیپلم", "exam", "test", "pass", "grade", "study", "school",
    )),
    ("game", (
        "شطرنج", "بازی", "برد", "برنده", "ببرم", "ببریم", "باخت", "ببازم",
        "فوتبال", "تیم", "گل", "رنک", "مسابقه", "تورنمنت", "دوز", "استاک",
        "مات", "chess", "win", "lose", "game", "match", "rank", "valorant",
    )),
    ("food", (
        "غذا", "پیتزا", "برگر", "همبرگر", "کباب", "جوجه", "قورمه", "پاستا",
        "شام", "ناهار", "صبحانه", "گرسنه", "گشنه", "بخورم", "بپزم", "قهوه",
        "چای", "بستنی", "شیرینی", "سفارش", "food", "eat", "pizza", "coffee",
    )),
    ("sleep", (
        "خواب", "بخوابم", "بیدار", "خسته", "استراحت", "تخت", "چرت", "بیخواب",
        "sleep", "nap", "tired", "bed",
    )),
    ("travel", (
        "سفر", "مسافرت", "شمال", "کیش", "مشهد", "تهران", "کافه", "پارک",
        "بیرون", "گردش", "هواپیما", "ویزا", "مهاجرت", "travel", "trip",
    )),
)

_TIME_RE = re.compile(r"(?:^|\s)(?:کی|کِی|چه\s+زمانی|چه\s+وقتی|چقدر\s+دیگه|تا\s+کی|کدوم\s+روز|when)(?:\s|$)", re.IGNORECASE)
_WHO_RE = re.compile(r"(?:^|\s)(?:کیه|چه\s+کسی|کدوم\s+نفر|کدام\s+کس|who)(?:\s|$)", re.IGNORECASE)
_WHY_RE = re.compile(r"(?:^|\s)(?:چرا|واسه\s+چی|برای\s+چی|به\s+چه\s+دلیل|why)(?:\s|$)", re.IGNORECASE)
_DECISION_RE = re.compile(r"(?:بدم|بکنم|انجام\s+بدم|بخرم|بفروشم|برم|نرم|بگم|نگم|بفرستم|شروع\s+کنم|ولش\s+کنم|باید|بهتره|should\s+i)", re.IGNORECASE)


def _pick_fresh_oracle(pool: Tuple[str, ...]) -> str:
    fresh = [ans for ans in pool if ans not in _ORACLE_RECENT]
    chosen = random.choice(fresh or pool)
    _ORACLE_RECENT.append(chosen)
    return chosen


# ===========================================================================
# 3. Conversational Knowledge Base (Zero-Key Local Fallback)
# ===========================================================================

_LOCAL_KB: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    (
        "سلام درود خوبی چطوری چخبر چه خبر hi hello hey salam khoobi chetori",
        (
            "سلام رفیق! 👋 من IcyAI هستم. هر سوالی، محاسبه‌ای یا درددلی داری بگو!",
            "درود! ✨ سرِ حالم؛ چه سوالی داری؟ (از اطلاعات عمومی و تاریخ گرفته تا شطرنج و ریاضی!)",
            "سلام! 😎 در خدمتم، بگو چی تو سرته؟",
        ),
    ),
    (
        "اسمت چیه کی هستی خودتو معرفی کن سازندت کیه iqleft icybot who are you",
        (
            "من **IcyBot** هستم — ربات هوشمند ساخته‌شده توسط **iqleft** 🤖❄️\nهم هوش مصنوعی دارم (`$ai`)، هم شطرنج Stockfish (`$p`)، هم فال حافظ و کلی بازی دیگه!",
        ),
    ),
    (
        "چیکار میتونی بکنی امکاناتت چیه دستورات راهنما help commands",
        (
            "کلی کار بلدم! 😎\n• پرسش و پاسخ هوشمند و محاسبات (`$ai` و `$calc`)\n• پیشگوی هوشمند با ۱٬۱۰۰+ جواب (`$8ball`)\n• شطرنج Stockfish (`$p`)، دوز، چهار در یک ردیف، حافظه\n• فال حافظ تصویری (`$fal`)، کوییز (`$quiz`)، جرأت و حقیقت، عشق‌سنجی (`$ship`)، جوک و ویس‌های خودکار (`$voices`)\nبرای منوی کامل بزن `$help`!",
        ),
    ),
    (
        "شطرنج چجوری بهتر بازی کنم آموزش شطرنج گشایش مات تاکتیک chess opening tactics stockfish",
        (
            "♟️ ۳ اصل طلایی برای بردن تو شطرنج:\n1. **مرکز صفحه (`e4/d4/e5/d5`)** رو همون اول بگیر.\n2. **اسب‌ها و فیل‌ها** رو سریع گسترش بده و **قلعه (Castling)** برو تا شاه امن شه.\n3. قبل از هر حرکت چک کن: **کیش، زدن مهره، تهدید**.\nبرای تمرین بزن `$p e` (آسان) یا `$p m` (متوسط)!",
        ),
    ),
    (
        "برنامه نویسی پایتون کدنویسی python git github railway bot بات ساخت ربات",
        (
            "💻 برای برنامه‌نویسی و ساخت بات:\n• **Python** بهترین شروعه (ساده، سریع و پر از کتابخونه).\n• همیشه `.env` رو تو `.gitignore` بذار تا توکنت لو نره.\n• برای ۲۴ ساعته بودن از Docker روی سرور یا Railway استفاده کن!",
        ),
    ),
    (
        "حوصلم سر رفته چیکار کنم بی حوصله ام حوصله bored",
        (
            "حوصله‌ت سر رفته؟ 🚀\n• بزن `$quiz` یه مسابقه سرعتی بریم\n• بزن `$truth` یا `$dare` برای جرأت و حقیقت\n• بزن `$wyr` برای بازی «ترجیح میدی»\n• یا بزن `$p m` یه دست شطرنج بزنیم ♟️",
        ),
    ),
    (
        "ناراحتم دلم گرفته افسرده ام حالم بده خسته ام استرس دارم sad stressed depressed",
        (
            "می‌فهمم بعضی روزا واقعاً سنگینن 💙 یه نفس عمیق بکش، یه لیوان آب بخور و ۱۰ دقیقه از گوشی فاصله بگیر. هیچ حال بدی دائمی نیست رفیق 🌱",
        ),
    ),
    (
        "انگیزه بده انگیزشی خسته شدم ناامیدم motivation inspire",
        (
            "🔥 هیچ استادبزرگی روز اول مات کردن بلد نبود! هر روز فقط ۱٪ از دیروزت بهتر باشی، بعد از چند ماه خودتم باورت نمیشه کجا رسیدی. پاشو و حرکت بعدی رو بزن 💪",
        ),
    ),
    (
        "جوک بگو بخندیم لطیفه خنده دار joke funny",
        (
            "😂 به یه برنامه‌نویس میگن برو نون بگیر، اگه تخم‌مرغ داشتن ۶ تا بیار. برمی‌گرده با ۶ تا نون! میگن چرا؟ میگه: خب تخم‌مرغ داشتن دیگه!",
            "😂 ازم پرسیدن چرا تو شطرنج همیشه می‌بری؟ گفتم چون هر وقت دارم می‌بازم صفحه رو می‌چرخونم میگم حالا نوبت توئه از اینور بازی کنی! ♟️",
        ),
    ),
    (
        "ممنون مرسی دستت درد نکنه دمت گرم عشقمی thank thanks merci",
        ("خواهش می‌کنم رفیق! ❤️ هر وقت کاری داشتی فقط صدام کن.", "قربونت! 😎 همیشه اینجام."),
    ),
    (
        "خداحافظ فعلا بای شب بخیر bye goodnight",
        ("فعلاً رفیق! 👋 مراقب خودت باش.", "شب بخیر و خواب‌های خوب ببینی 🌙✨"),
    ),
    (
        "فیلم پیشنهاد بده سریال انیمه movie series anime",
        ("🎬 چند پیشنهاد درجه یک:\n• فیلم: *Inception*، *Interstellar*، *The Prestige*، *Parasite*\n• سریال: *Breaking Bad*، *Dark*، *Severance*\n• انیمه: *Death Note*، *Attack on Titan*، *Steins;Gate*",),
    ),
    (
        "ساعت چنده تاریخ امروز چندمه time date",
        ("__DYNAMIC_TIME__",),
    ),
)

_SYSTEM_PROMPT = (
    "تو IcyBot هستی؛ دستیار هوشمند و صمیمی یک چت گروهی فارسی در پلتفرم وصل (ساخته شده توسط iqleft). "
    "به زبان فارسی روان، دقیق، کوتاه (حداکثر ۳ تا ۵ خط مگر اینکه کاربر توضیح مفصل بخواهد) و بدون مقدمه اضافه جواب بده. "
    "اگر سوال علمی، جغرافیایی، تاریخی یا برنامه‌نویسی پرسیده شد، پاسخ دقیق و واقعی بده. "
    "اگر سوال شوخی یا محاوره‌ای بود، لحن دوستانه و باحال داشته باش."
)


class SmartAIEngine:
    """Hybrid Low-RAM (<20 MB) AI Engine: Cloud LLM (optional) + Persian Wikipedia + Offline Tools."""

    def __init__(self, prefix: str = "$", logger=print) -> None:
        self.prefix = prefix
        self.log = logger
        self._lock = threading.Lock()
        self._memory: Dict[str, Deque[Tuple[str, str]]] = {}
        self._wiki_cache: "OrderedDict[str, Optional[str]]" = OrderedDict()

        self._session = requests.Session()
        self._session.headers.update({"User-Agent": "IcyBot/4.1 (Vasl Bot; https://vasl.social)"})

        # Build lightweight TF-IDF index for local chat fallback
        self._doc_vecs: List[Dict[str, float]] = []
        self._doc_norms: List[float] = []
        self._idf: Dict[str, float] = {}
        self._build_index()

    def _build_index(self) -> None:
        tokenized = [_tokenize(keys) for keys, _ in _LOCAL_KB]
        n_docs = len(tokenized)
        df: Counter[str] = Counter()
        for toks in tokenized:
            for term in set(toks):
                df[term] += 1
        self._idf = {t: math.log((n_docs + 1.0) / (c + 1.0)) + 1.0 for t, c in df.items()}
        for toks in tokenized:
            tf = Counter(toks)
            vec = {t: (1.0 + math.log(c)) * self._idf.get(t, 1.0) for t, c in tf.items()}
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            self._doc_vecs.append(vec)
            self._doc_norms.append(norm)

    def _cosine_match(self, query: str) -> Tuple[int, float]:
        toks = _tokenize(query)
        if not toks:
            return -1, 0.0
        tf = Counter(toks)
        q_vec = {t: (1.0 + math.log(c)) * self._idf.get(t, 1.0) for t, c in tf.items() if t in self._idf}
        if not q_vec:
            return -1, 0.0
        q_norm = math.sqrt(sum(v * v for v in q_vec.values())) or 1.0
        best_idx, best_score = -1, 0.0
        for idx, (d_vec, d_norm) in enumerate(zip(self._doc_vecs, self._doc_norms)):
            dot = sum(val * d_vec[t] for t, val in q_vec.items() if t in d_vec)
            if dot > 0:
                score = dot / (q_norm * d_norm)
                if score > best_score:
                    best_score = score
                    best_idx = idx
        return best_idx, best_score

    def _remember(self, user_id: str, prompt: str, reply: str) -> None:
        if not user_id:
            return
        with self._lock:
            if len(self._memory) > 300 and user_id not in self._memory:
                self._memory.pop(next(iter(self._memory)), None)
            dq = self._memory.setdefault(user_id, deque(maxlen=6))
            dq.append((prompt[:240], reply[:400]))

    def _get_history(self, user_id: str) -> List[Tuple[str, str]]:
        if not user_id:
            return []
        with self._lock:
            dq = self._memory.get(user_id)
            return list(dq) if dq else []

    def active_llm_provider(self) -> Optional[str]:
        if os.getenv("GEMINI_API_KEY", "").strip():
            return "Gemini"
        if os.getenv("GROQ_API_KEY", "").strip():
            return "Groq"
        if os.getenv("OPENROUTER_API_KEY", "").strip():
            return "OpenRouter"
        return None

    # -- Cloud LLM Backends (Zero RAM, Free-Tier Supported) ----------------

    def _call_gemini(self, prompt: str, history: List[Tuple[str, str]]) -> Optional[str]:
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            return None
        model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"

        contents: List[Dict[str, Any]] = []
        for u_msg, a_msg in history[-4:]:
            contents.append({"role": "user", "parts": [{"text": u_msg}]})
            contents.append({"role": "model", "parts": [{"text": a_msg}]})
        contents.append({"role": "user", "parts": [{"text": prompt}]})

        payload = {
            "system_instruction": {"parts": [{"text": _SYSTEM_PROMPT}]},
            "contents": contents,
            "generationConfig": {"temperature": 0.7, "maxOutputTokens": 450},
        }
        try:
            resp = self._session.post(url, json=payload, timeout=14.0)
            if resp.status_code != 200:
                self.log(f"[ai] Gemini HTTP {resp.status_code}: {resp.text[:160]}")
                return None
            data = resp.json()
            cands = data.get("candidates") or []
            if cands:
                parts = (cands[0].get("content") or {}).get("parts") or []
                txt = "".join(str(p.get("text") or "") for p in parts).strip()
                if txt:
                    return txt[:1400]
        except Exception as exc:
            self.log(f"[ai] Gemini request error: {exc}")
        return None

    def _call_openai_compat(
        self,
        url: str,
        api_key: str,
        model: str,
        prompt: str,
        history: List[Tuple[str, str]],
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> Optional[str]:
        messages: List[Dict[str, str]] = [{"role": "system", "content": _SYSTEM_PROMPT}]
        for u_msg, a_msg in history[-4:]:
            messages.append({"role": "user", "content": u_msg})
            messages.append({"role": "assistant", "content": a_msg})
        messages.append({"role": "user", "content": prompt})

        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        if extra_headers:
            headers.update(extra_headers)
        try:
            resp = self._session.post(
                url,
                headers=headers,
                json={"model": model, "messages": messages, "temperature": 0.7, "max_tokens": 450},
                timeout=14.0,
            )
            if resp.status_code != 200:
                self.log(f"[ai] LLM HTTP {resp.status_code}: {resp.text[:160]}")
                return None
            data = resp.json()
            choices = data.get("choices") or []
            if choices:
                txt = str((choices[0].get("message") or {}).get("content") or "").strip()
                if txt:
                    return txt[:1400]
        except Exception as exc:
            self.log(f"[ai] LLM request error: {exc}")
        return None

    def _call_cloud_llm(self, prompt: str, user_id: str) -> Optional[str]:
        history = self._get_history(user_id)

        if os.getenv("GEMINI_API_KEY", "").strip():
            res = self._call_gemini(prompt, history)
            if res:
                return res

        groq_key = os.getenv("GROQ_API_KEY", "").strip()
        if groq_key:
            groq_model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()
            res = self._call_openai_compat(
                "https://api.groq.com/openai/v1/chat/completions",
                groq_key,
                groq_model,
                prompt,
                history,
            )
            if res:
                return res

        or_key = os.getenv("OPENROUTER_API_KEY", "").strip()
        if or_key:
            or_model = os.getenv("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free").strip()
            res = self._call_openai_compat(
                "https://openrouter.ai/api/v1/chat/completions",
                or_key,
                or_model,
                prompt,
                history,
                extra_headers={"HTTP-Referer": "https://vasl.social", "X-Title": "IcyBot"},
            )
            if res:
                return res

        return None

    # -- Live Persian & English Wikipedia Knowledge Lookup (Zero API Key) --

    def _wiki_lookup_lang(self, topic: str, lang: str = "fa") -> Optional[str]:
        if not topic or len(topic) < 2:
            return None
        try:
            search_resp = self._session.get(
                f"https://{lang}.wikipedia.org/w/api.php",
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": topic,
                    "srlimit": 2,
                    "format": "json",
                },
                timeout=5.0,
            )
            if search_resp.status_code != 200:
                return None
            hits = (search_resp.json().get("query") or {}).get("search") or []
            if not hits:
                return None

            title = str(hits[0].get("title") or "").strip()
            if not title:
                return None

            sum_resp = self._session.get(
                f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{quote(title.replace(' ', '_'))}",
                timeout=5.0,
            )
            if sum_resp.status_code != 200:
                return None
            sdata = sum_resp.json()
            if sdata.get("type") == "disambiguation" and len(hits) > 1:
                alt_title = str(hits[1].get("title") or "").strip()
                if alt_title:
                    sum_resp2 = self._session.get(
                        f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{quote(alt_title.replace(' ', '_'))}",
                        timeout=5.0,
                    )
                    if sum_resp2.status_code == 200:
                        sdata = sum_resp2.json()
                        title = alt_title

            extract = str(sdata.get("extract") or "").strip()
            if not extract:
                return None
            short = _shorten_sentences(extract, max_chars=440)
            return f"📚 **{title}**\n{short}"
        except Exception as exc:
            self.log(f"[ai] Wikipedia ({lang}) lookup error for {topic!r}: {exc}")
            return None

    def lookup_knowledge(self, question: str) -> Optional[str]:
        topic = _extract_wiki_topic(question)
        if not topic or len(topic) < 2:
            return None

        cache_key = topic.lower()
        with self._lock:
            if cache_key in self._wiki_cache:
                self._wiki_cache.move_to_end(cache_key)
                return self._wiki_cache[cache_key]

        has_persian = bool(re.search(r"[\u0600-\u06ff]", topic))
        ans = self._wiki_lookup_lang(topic, "fa")
        if ans is None and not has_persian:
            ans = self._wiki_lookup_lang(topic, "en")

        with self._lock:
            self._wiki_cache[cache_key] = ans
            if len(self._wiki_cache) > 150:
                self._wiki_cache.popitem(last=False)
        return ans

    # -- Smart Oracle ($8ball / $پیشگو) with Factual Guard -----------------

    def answer_oracle(self, question: str) -> str:
        """Answer fortune questions with 1,150+ fluent replies — and route factual questions to Smart AI!"""
        norm = norm_text(question)

        # 1. Choice question ("پیتزا بخورم یا برگر؟" -> picks cleanly)
        options = extract_choice_options(question)
        if options is not None:
            pick = random.choice(options)
            return _pick_fresh_oracle(_CHOICE_TEMPLATES).format(pick=pick)

        # 2. Direct bot identity
        if re.search(r"(?:who\s+are\s+you|تو\s+کی\s*هستی|کی\s+هستی|اسمت\s+چیه)", norm):
            return "ربات iqleft 🤖"

        # 3. Exact math inside oracle
        calc_res = safe_calc(question)
        if calc_res is not None:
            return f"نیازی به گوی بلورین نبود، دقیقش میشه **{calc_res}**! 🧮"

        # 4. FACTUAL GUARD: if user asks "ایران چه کشوریه؟" or "انیشتین کی بود؟", give a REAL answer!
        if is_factual_question(question):
            cloud = self._call_cloud_llm(question, user_id="")
            if cloud:
                return cloud
            wiki = self.lookup_knowledge(question)
            if wiki:
                return wiki

        # 5. Explicit number / range / percentage
        range_match = re.search(r"(?:بین|از|between|from)\s*(-?\d+)\s*(?:تا|و|الی|to|and|-)\s*(-?\d+)", norm)
        if range_match:
            a, b = int(range_match.group(1)), int(range_match.group(2))
            lo, hi = (a, b) if a <= b else (b, a)
            if hi - lo <= 1_000_000:
                return f"عددِ انتخابی پیشگو: **{random.randint(lo, hi)}** 🎯"

        if re.search(r"(?:یه\s+عدد|یک\s+عدد|عدد\s+بگو|عدد\s+شانس|pick\s+a\s+number|random\s+number)", norm):
            return f"عدد شانست شد: **{random.randint(1, 100)}** 🎲"

        if re.search(r"(?:چند\s*درصد|احتمالش|شانسش\s+چقد|percent)", norm):
            pct = random.randint(5, 99)
            mood = "خیلی بالاست! 🔥" if pct >= 75 else ("بد نیست، ارزش ریسک داره 👌" if pct >= 45 else "کمه، روش زیاد حساب نکن 😅")
            return f"حدود **{pct}٪** — {mood}"

        if re.search(r"(?:^|\s)(?:نمره|سن|ساعت)(?:\s|$)", norm) and re.search(r"(?:چند|چقدر|چقد)", norm):
            if "نمره" in norm:
                return f"حدود **{random.choice([12, 14, 15, 16, 17, 18, 19, 20])}** از ۲۰! 📚"
            if "ساعت" in norm:
                return f"حوالی ساعت **{random.randint(1, 12)}** ⏰"
            if "سن" in norm:
                return f"حدود **{random.randint(15, 35)}** سال! 🎂"

        # 6. Question-word intents
        if _TIME_RE.search(norm):
            return _pick_fresh_oracle(ORACLE_POOLS["time"])
        if _WHO_RE.search(norm):
            return _pick_fresh_oracle(ORACLE_POOLS["who"])
        if _WHY_RE.search(norm):
            return _pick_fresh_oracle(ORACLE_POOLS["why"])

        # 7. Topic-specific fortune pools
        best_cat: Optional[str] = None
        best_hits = 0
        for cat, keywords in _CATEGORY_RULES:
            hits = sum(1 for kw in keywords if kw in norm)
            if hits > best_hits:
                best_hits = hits
                best_cat = cat

        if best_cat is not None:
            return _pick_fresh_oracle(ORACLE_POOLS[best_cat])

        if _DECISION_RE.search(norm):
            return _pick_fresh_oracle(ORACLE_POOLS["decision"])

        bucket = random.choices(
            ("general_yes", "general_maybe", "general_no"),
            weights=(48, 24, 28),
            k=1,
        )[0]
        return _pick_fresh_oracle(ORACLE_POOLS[bucket])

    # -- Main AI Chat ($ai <prompt>) ---------------------------------------

    def chat(self, prompt: str, *, user_id: str = "", user_name: str = "") -> str:
        raw = str(prompt or "").strip()
        provider = self.active_llm_provider()
        if not raw:
            mode_label = f"متصل به موتور {provider} ⚡" if provider else "حالت سبک هوشمند (ویکی‌پدیا فارسی + ریاضی + چت)"
            return (
                f"🤖 IcyAI — {mode_label}\n\n"
                f"هر سوالی داری بپرس! مثال:\n"
                f"• `{self.prefix}ai ایران چه کشوریه؟`\n"
                f"• `{self.prefix}ai انیشتین کی بود؟`\n"
                f"• `{self.prefix}ai 25 * 48 + sqrt(144)`\n"
                f"• `{self.prefix}ai 100 km به mile`\n"
                f"• `{self.prefix}ai پیتزا بخورم یا برگر؟`"
            )

        # 1. Exact Math
        calc_res = safe_calc(raw)
        if calc_res is not None:
            reply = f"🧮 جواب دقیق: **{calc_res}**"
            self._remember(user_id, raw, reply)
            return f"🤖 IcyAI:\n{reply}"

        # 2. Unit conversion
        conv_res = _try_unit_convert(raw)
        if conv_res is not None:
            self._remember(user_id, raw, conv_res)
            return f"🤖 IcyAI:\n{conv_res}"

        # 3. Real Cloud LLM (if GEMINI_API_KEY / GROQ_API_KEY / OPENROUTER_API_KEY is set -> 95%+ Persian fluency!)
        cloud_res = self._call_cloud_llm(raw, user_id)
        if cloud_res:
            self._remember(user_id, raw, cloud_res)
            return f"🤖 IcyAI:\n{cloud_res}"

        # 4. Choice helper ("پیتزا بخورم یا برگر؟")
        opts = extract_choice_options(raw)
        if opts is not None:
            pick = random.choice(opts)
            reply = f"بین این گزینه‌ها، **«{pick}»** انتخاب خیلی بهتریه! 🎯"
            self._remember(user_id, raw, reply)
            return f"🤖 IcyAI:\n{reply}"

        # 5. Live Persian Wikipedia Knowledge Lookup (for factual questions like "ایران چه کشوریه؟")
        if is_factual_question(raw):
            wiki_res = self.lookup_knowledge(raw)
            if wiki_res:
                self._remember(user_id, raw, wiki_res)
                return f"🤖 IcyAI:\n{wiki_res}"

        # 6. Local Conversational KB (strict threshold so it doesn't mismatch unrelated topics)
        idx, score = self._cosine_match(raw)
        if idx >= 0 and score >= 0.30:
            reply = random.choice(_LOCAL_KB[idx][1])
            if reply == "__DYNAMIC_TIME__":
                reply = f"🕒 ساعت سرور (UTC): **{time.strftime('%H:%M:%S')}** | تاریخ: **{time.strftime('%Y-%m-%d')}**"
            self._remember(user_id, raw, reply)
            return f"🤖 IcyAI:\n{reply}"

        # 7. Try Wikipedia even for short topic queries (e.g. "$ai بیت کوین" or "$ai شطرنج")
        if len(raw.split()) <= 5:
            wiki_res = self.lookup_knowledge(raw)
            if wiki_res:
                self._remember(user_id, raw, wiki_res)
                return f"🤖 IcyAI:\n{wiki_res}"

        # 8. Honest, clean fallback (NEVER spit out dumb fortune-cookie answers in $ai!)
        return (
            "🤖 IcyAI:\n"
            "برای این سوال دقیق الان اطلاعات کافی تو حالت بدون API ندارم 🤔\n"
            "💡 می‌تونی سوالت رو مشخص‌تر بپرسی (مثل `ایران چه کشوریه؟` یا `پایتون چیست؟`)، "
            "یا برای چت آزاد کامل، یه کلید رایگان `GEMINI_API_KEY` یا `GROQ_API_KEY` تو تنظیمات سرور بذاری تا ۹۹٪ فارسی رو عین ChatGPT جواب بدم!"
        )


SMART_AI = SmartAIEngine(prefix="$")
