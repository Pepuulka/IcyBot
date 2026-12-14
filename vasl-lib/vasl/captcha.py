"""Cap proof-of-work captcha solver.

Vasl's login/registration flow can answer ``CAPTCHA_REQUIRED`` and expects a
``capToken``. The token is obtained by solving 50 small proof-of-work
challenges:

1. ``POST /captcha/challenge`` → ``{"token": ..., "challenge": {"c":50,"s":32,"d":4}}``
2. For ``k = 1..c`` derive ``salt = prng(token+k, s)`` and
   ``target = prng(token+k+"d", d)`` with the widget's FNV-1a/xorshift32 PRNG.
3. Find a nonce ``n`` where ``sha256(salt + str(n))`` starts with ``target``.
4. ``POST /captcha/redeem {"token": ..., "solutions": [n, ...]}`` → ``capToken``.

The algorithm is rebuilt from the widget's JavaScript; the hashes are standard
SHA-256 and the PRNG is deterministic, so a solution can be verified offline.
"""

from __future__ import annotations

import hashlib
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Tuple

from .config import CAPTCHA_BASE
from .errors import CaptchaError, VaslError
from .http import Transport

__all__ = [
    "fnv1a_32",
    "prng_hex",
    "solve_nonce",
    "challenge_pairs",
    "solve_payload",
    "solve_captcha",
]

FNV_OFFSET = 2166136261
FNV_PRIME = 16777619


def fnv1a_32(text: str) -> int:
    value = FNV_OFFSET
    for char in text:
        value ^= ord(char)
        value = (value * FNV_PRIME) & 0xFFFFFFFF
    return value


def prng_hex(seed: str, length: int) -> str:
    """Deterministic hex expansion (xorshift32 seeded by FNV-1a)."""

    if length <= 0:
        return ""
    state = fnv1a_32(seed)
    out = []
    while sum(len(chunk) for chunk in out) < length:
        state = (state ^ (state << 13)) & 0xFFFFFFFF
        state = (state ^ (state >> 17)) & 0xFFFFFFFF
        state = (state ^ (state << 5)) & 0xFFFFFFFF
        out.append(format(state, "08x"))
    return "".join(out)[:length]


def solve_nonce(salt: str, target_hex: str, max_nonce: int = 30_000_000) -> int:
    """Find ``n`` with ``sha256(salt + str(n))`` beginning with ``target_hex``."""

    target = str(target_hex or "").lower()
    bits = 4 * len(target)
    if bits <= 0:
        return 0

    full, rem = divmod(bits, 8)
    padded = target if len(target) % 2 == 0 else target + "0"
    prefix = bytes.fromhex(padded)[:full]
    tail = bytes.fromhex(padded)[full : full + 1]
    mask = ((255 << (8 - rem)) & 255) if rem else 0
    expected_tail = (tail[0] & mask) if tail and rem else None

    salt_bytes = salt.encode("utf-8")
    digest = hashlib.sha256
    for nonce in range(max_nonce):
        raw = digest(salt_bytes + b"%d" % nonce).digest()
        if raw[:full] != prefix:
            continue
        if expected_tail is None or (raw[full] & mask) == expected_tail:
            return nonce
    raise CaptchaError(
        f"no proof-of-work solution within {max_nonce} nonces "
        f"(target {bits}-bit — malformed challenge?)"
    )


def challenge_pairs(challenge: Any, token: str) -> List[Tuple[str, str]]:
    """Normalise both documented challenge shapes into ``(salt, target)`` pairs."""

    if isinstance(challenge, list):
        return [(str(pair[0]), str(pair[1])) for pair in challenge if len(pair) >= 2]
    if not isinstance(challenge, dict):
        raise ValueError(f"unsupported captcha challenge payload: {challenge!r}")

    count = int(challenge.get("c", 50) or 0)
    salt_len = int(challenge.get("s", 32) or 0)
    target_len = int(challenge.get("d", 4) or 0)
    return [
        (prng_hex(f"{token}{k}", salt_len), prng_hex(f"{token}{k}d", target_len))
        for k in range(1, count + 1)
    ]


def _solve_pair(pair: Tuple[str, str]) -> int:
    """Picklable worker — a lambda cannot cross a process boundary."""

    return solve_nonce(*pair)


def _solve_pairs(pairs: List[Tuple[str, str]], workers: int) -> List[int]:
    """Solve pairs in parallel, preferring processes to dodge the GIL.

    SHA-256 hashing is pure Python-dispatch CPU work, so a process pool gives
    real speedup; platforms that forbid process pools (or a broken spawn
    environment) fall back to threads, which is still faster than serial work
    because ``hashlib`` releases the GIL for each digest.
    """

    try:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(_solve_pair, pairs))
    except (OSError, RuntimeError, ImportError, NotImplementedError, PermissionError):
        pass
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(_solve_pair, pairs))


def solve_payload(payload: Any, *, workers: int = 1) -> Tuple[str, List[int]]:
    """Return ``(challenge_token, solutions)`` for a challenge response."""

    if not isinstance(payload, dict):
        raise ValueError("captcha challenge response is not an object")
    token = payload.get("token")
    challenge = payload.get("challenge")
    if not token or challenge is None:
        raise ValueError("captcha challenge response is missing token/challenge")

    pairs = challenge_pairs(challenge, str(token))
    if workers and workers > 1 and len(pairs) > 1:
        solutions = _solve_pairs(pairs, min(int(workers), 16))
    else:
        solutions = [solve_nonce(salt, target) for salt, target in pairs]
    return str(token), solutions


def solve_captcha(
    base_url: str = CAPTCHA_BASE,
    *,
    transport: Optional[Transport] = None,
    timeout: float = 20.0,
    workers: int = 1,
) -> str:
    """Solve a fresh challenge and return the ``capToken``.

    >>> from vasl import solve_captcha
    >>> cap_token = solve_captcha()   # ~1-3 s of hashing
    """

    owns_transport = transport is None
    http = transport or Transport(base_url, timeout=timeout, retries=1)
    try:
        payload: Optional[Dict[str, Any]] = None
        last_error: Optional[Exception] = None
        for path in ("/challenge", "/challenges"):
            try:
                payload = http.post(path, json_body={})
                break
            except VaslError as exc:
                last_error = exc
                continue
        if payload is None:
            raise CaptchaError(f"captcha challenge failed: {last_error}")

        token, solutions = solve_payload(payload, workers=workers)
        redeemed = http.post(
            "/redeem", json_body={"token": token, "solutions": solutions}
        )
        if not isinstance(redeemed, dict) or not redeemed.get("success"):
            raise CaptchaError(f"captcha redeem rejected: {redeemed!r}")
        cap_token = redeemed.get("token") or token
        return str(cap_token)
    finally:
        if owns_transport:
            http.close()
