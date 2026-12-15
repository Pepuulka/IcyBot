"""API-Only AI Engine for IcyBot ($ai & $8ball / $پیشگو) + Safe Calculator ($calc).

Zero offline AI models, zero local KB fallback, zero Wikipedia scraping, <5 MB RAM.
Routes every $ai and $8ball request directly to real Cloud LLM APIs in priority order:
  1. Google Gemini API  (GEMINI_API_KEY, default model: gemini-2.5-flash)
  2. Groq Cloud API     (GROQ_API_KEY, default model: llama-3.3-70b-versatile)
  3. OpenRouter API     (OPENROUTER_API_KEY, default model: meta-llama/llama-3.3-70b-instruct:free)
"""
from __future__ import annotations

import ast
import math
import operator
import os
import re
import threading
from collections import deque
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

import requests
from vasl.utils import normalize_digits

AI_COMMANDS = {"ai", "هوش", "چت", "ask", "ای_ای", "هوش_مصنوعی"}
CALC_COMMANDS = {"calc", "حساب", "ماشین_حساب", "ماشینحساب"}

_AI_SYSTEM_PROMPT = (
    "تو IcyBot هستی؛ دستیار هوشمند و صمیمی یک چت فارسی در پلتفرم وصل. "
    "به زبان فارسی روان، دقیق، طبیعی و کوتاه (معمولاً ۲ تا ۶ خط، مگر اینکه کاربر توضیح مفصل بخواهد) پاسخ بده. "
    "مقدمه اضافه ننویس و مستقیم اصل جواب را بده. اگر سوال علمی، تاریخی، جغرافیایی یا کدنویسی بود پاسخ دقیق و واقعی بده."
)

_ORACLE_SYSTEM_PROMPT = (
    "تو «پیشگوی هوشمند IcyBot» (دستور $8ball) در یک گروه فارسی هستی. "
    "اگر سوال کاربر پیشگویی، شانسی، روزمره یا دوگزینه‌ای بود (مثل «امروز برنده میشم؟» یا «پیتزا بخورم یا برگر؟»)، "
    "با لحن جذاب، بامزه و کوتاه (۱ تا ۳ جمله) و ایموجی مناسب یک پیش‌بینی قطعی و خواندنی بده. "
    "اما اگر سوال کاربر علمی، واقعی یا اطلاعات عمومی بود (مثل «ایران چه کشوریه؟» یا «پایتخت فرانسه کجاست؟»)، "
    "جواب چرت‌وپرت و طالع‌بینی نده؛ بلکه پاسخ واقعی، دقیق و کوتاه فارسی بده."
)

# ===========================================================================
# Safe AST Calculator (exclusively for $calc)
# ===========================================================================

_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}
_FUNCS = {
    "sqrt": math.sqrt,
    "abs": abs,
    "round": round,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "log": math.log10,
    "ln": math.log,
    "ceil": math.ceil,
    "floor": math.floor,
}


def safe_calc(expr: str) -> Optional[str]:
    """Safely evaluate basic math expressions for $calc."""
    raw = normalize_digits(str(expr or "")).strip()
    raw = raw.replace("×", "*").replace("÷", "/").replace("^", "**").replace("،", ".")
    raw = re.sub(
        r"^(?:حساب\s+کن|محاسبه\s+کن|چند\s+میشه|میشه\s+چند|calculate|calc)\s+",
        "",
        raw,
        flags=re.IGNORECASE,
    )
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


# ===========================================================================
# API-Only LLM Client (Gemini -> Groq -> OpenRouter)
# ===========================================================================

class SmartAIEngine:
    """Pure API-backed AI engine with per-user conversation memory."""

    def __init__(self, prefix: str = "$", logger: Callable[..., None] = print) -> None:
        self.prefix = prefix
        self.log = logger
        self._lock = threading.Lock()
        self._memory: Dict[str, Deque[Tuple[str, str]]] = {}
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": "IcyBot/5.0"})

    def configured_providers(self) -> List[str]:
        providers: List[str] = []
        if os.getenv("GEMINI_API_KEY", "").strip():
            providers.append("Gemini")
        if os.getenv("GROQ_API_KEY", "").strip():
            providers.append("Groq")
        if os.getenv("OPENROUTER_API_KEY", "").strip():
            providers.append("OpenRouter")
        return providers

    def active_llm_provider(self) -> Optional[str]:
        provs = self.configured_providers()
        return provs[0] if provs else None

    def _remember(self, user_id: str, prompt: str, reply: str) -> None:
        if not user_id:
            return
        with self._lock:
            if len(self._memory) > 300 and user_id not in self._memory:
                self._memory.pop(next(iter(self._memory)), None)
            dq = self._memory.setdefault(user_id, deque(maxlen=6))
            dq.append((prompt[:300], reply[:500]))

    def _get_history(self, user_id: str) -> List[Tuple[str, str]]:
        if not user_id:
            return []
        with self._lock:
            dq = self._memory.get(user_id)
            return list(dq) if dq else []

    def clear_memory(self, user_id: str) -> None:
        if not user_id:
            return
        with self._lock:
            self._memory.pop(user_id, None)

    def _call_gemini(
        self,
        prompt: str,
        system_prompt: str,
        history: List[Tuple[str, str]],
        *,
        temperature: float = 0.7,
        max_tokens: int = 500,
    ) -> Optional[str]:
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            return None

        configured_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
        models_to_try = [configured_model]
        if configured_model != "gemini-2.0-flash":
            models_to_try.append("gemini-2.0-flash")

        contents: List[Dict[str, Any]] = []
        for u_msg, a_msg in history[-5:]:
            contents.append({"role": "user", "parts": [{"text": u_msg}]})
            contents.append({"role": "model", "parts": [{"text": a_msg}]})
        contents.append({"role": "user", "parts": [{"text": prompt}]})

        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }

        for model in models_to_try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            try:
                resp = self._session.post(url, json=payload, timeout=18.0)
                if resp.status_code != 200:
                    self.log(f"[ai] Gemini ({model}) HTTP {resp.status_code}: {resp.text[:180]}")
                    if resp.status_code in {400, 404}:
                        continue
                    return None
                data = resp.json()
                cands = data.get("candidates") or []
                if cands:
                    parts = (cands[0].get("content") or {}).get("parts") or []
                    txt = "".join(str(p.get("text") or "") for p in parts).strip()
                    if txt:
                        return txt[:1600]
            except Exception as exc:
                self.log(f"[ai] Gemini ({model}) request error: {exc}")
                return None
        return None

    def _call_openai_compat(
        self,
        provider_name: str,
        url: str,
        api_key: str,
        model: str,
        prompt: str,
        system_prompt: str,
        history: List[Tuple[str, str]],
        *,
        temperature: float = 0.7,
        max_tokens: int = 500,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> Optional[str]:
        messages: List[Dict[str, str]] = [{"role": "system", "content": system_prompt}]
        for u_msg, a_msg in history[-5:]:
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
                json={
                    "model": model,
                    "messages": messages,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                },
                timeout=18.0,
            )
            if resp.status_code != 200:
                self.log(f"[ai] {provider_name} HTTP {resp.status_code}: {resp.text[:180]}")
                return None
            data = resp.json()
            choices = data.get("choices") or []
            if choices:
                txt = str((choices[0].get("message") or {}).get("content") or "").strip()
                if txt:
                    return txt[:1600]
        except Exception as exc:
            self.log(f"[ai] {provider_name} request error: {exc}")
        return None

    def _call_apis(
        self,
        prompt: str,
        system_prompt: str,
        history: List[Tuple[str, str]],
        *,
        temperature: float = 0.7,
        max_tokens: int = 500,
    ) -> Optional[str]:
        if os.getenv("GEMINI_API_KEY", "").strip():
            res = self._call_gemini(
                prompt, system_prompt, history, temperature=temperature, max_tokens=max_tokens
            )
            if res:
                return res

        groq_key = os.getenv("GROQ_API_KEY", "").strip()
        if groq_key:
            groq_model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip() or "llama-3.3-70b-versatile"
            res = self._call_openai_compat(
                "Groq",
                "https://api.groq.com/openai/v1/chat/completions",
                groq_key,
                groq_model,
                prompt,
                system_prompt,
                history,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            if res:
                return res

        or_key = os.getenv("OPENROUTER_API_KEY", "").strip()
        if or_key:
            or_model = (
                os.getenv("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free").strip()
                or "meta-llama/llama-3.3-70b-instruct:free"
            )
            res = self._call_openai_compat(
                "OpenRouter",
                "https://openrouter.ai/api/v1/chat/completions",
                or_key,
                or_model,
                prompt,
                system_prompt,
                history,
                temperature=temperature,
                max_tokens=max_tokens,
                extra_headers={"HTTP-Referer": "https://vasl.social", "X-Title": "IcyBot"},
            )
            if res:
                return res

        return None

    def _no_key_message(self) -> str:
        return (
            "⚠️ هیچ کلید API هوش مصنوعی تنظیم نشده است.\n"
            "لطفاً حداقل یکی از متغیرهای `GEMINI_API_KEY`، `GROQ_API_KEY` یا `OPENROUTER_API_KEY` را در تنظیمات سرور (Variables) وارد کنید."
        )

    def _api_failed_message(self) -> str:
        return "⏳ سرویس هوش مصنوعی الان پاسخ نداد (احتمالاً محدودیت موقت سرعت یا کلید نامعتبر). چند ثانیه بعد دوباره امتحان کن."

    def chat(self, prompt: str, *, user_id: str = "", user_name: str = "") -> str:
        raw = str(prompt or "").strip()
        providers = self.configured_providers()

        if not raw:
            if providers:
                prov_str = " ← ".join(providers)
                return (
                    f"🤖 IcyAI — متصل به API ({prov_str}) ⚡\n\n"
                    f"هر سوالی داری بپرس! مثال:\n"
                    f"• `{self.prefix}ai ایران چه کشوریه؟`\n"
                    f"• `{self.prefix}ai یه برنامه تمرینی برای شطرنج بنویس`\n"
                    f"• `{self.prefix}ai ریست` (پاک کردن حافظه مکالمه)"
                )
            return f"🤖 IcyAI\n\n{self._no_key_message()}"

        if raw.lower() in {"reset", "clear", "ریست", "پاک"}:
            self.clear_memory(user_id)
            return "🧹 حافظه مکالمه تو با IcyAI پاک شد."

        if not providers:
            return f"🤖 IcyAI:\n{self._no_key_message()}"

        history = self._get_history(user_id)
        user_prompt = f"[{user_name}]: {raw}" if user_name else raw
        ans = self._call_apis(user_prompt, _AI_SYSTEM_PROMPT, history, temperature=0.7, max_tokens=550)
        if not ans:
            return f"🤖 IcyAI:\n{self._api_failed_message()}"

        self._remember(user_id, raw, ans)
        return f"🤖 IcyAI:\n{ans}"

    def answer_oracle(self, question: str) -> str:
        """API-powered Persian Oracle for $8ball / $پیشگو."""
        if not self.configured_providers():
            return self._no_key_message()

        ans = self._call_apis(
            f"سوال کاربر از پیشگو: {question}",
            _ORACLE_SYSTEM_PROMPT,
            history=[],
            temperature=0.85,
            max_tokens=220,
        )
        if not ans:
            return self._api_failed_message()
        return ans


SMART_AI = SmartAIEngine(prefix="$")
