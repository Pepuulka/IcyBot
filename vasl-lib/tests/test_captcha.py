import hashlib

import pytest

from vasl.captcha import (
    challenge_pairs,
    fnv1a_32,
    prng_hex,
    solve_nonce,
    solve_payload,
)


def test_fnv1a_known_vectors():
    assert fnv1a_32("") == 2166136261
    assert fnv1a_32("a") == ((2166136261 ^ 97) * 16777619) & 0xFFFFFFFF


def test_prng_hex_is_deterministic_and_hex():
    first = prng_hex("seed", 40)
    assert first == prng_hex("seed", 40)
    assert len(first) == 40
    int(first, 16)  # raises if not hex
    assert prng_hex("seed", 8) != prng_hex("other", 8)


def test_challenge_pairs_from_counted_shape():
    pairs = challenge_pairs({"c": 3, "s": 8, "d": 2}, "tok")
    assert len(pairs) == 3
    assert pairs[0][0] == prng_hex("tok1", 8)
    assert pairs[0][1] == prng_hex("tok1d", 2)
    assert pairs[2][0] == prng_hex("tok3", 8)
    assert all(len(salt) == 8 and len(target) == 2 for salt, target in pairs)


def test_challenge_pairs_from_list_shape():
    assert challenge_pairs([["salt", "ab"], ["s2", "cd"]], "ignored") == [
        ("salt", "ab"),
        ("s2", "cd"),
    ]


def test_solve_nonce_finds_a_valid_prefix():
    salt = "SALT-salt"
    target = hashlib.sha256(salt.encode() + b"1234").hexdigest()[:4]
    nonce = solve_nonce(salt, target, max_nonce=2_000_000)
    digest = hashlib.sha256(salt.encode() + str(nonce).encode()).hexdigest()
    assert digest.startswith(target)


def test_solve_nonce_rejects_impossible_target():
    with pytest.raises(RuntimeError):
        solve_nonce("salt", "0" * 64, max_nonce=10)


def test_solve_payload_returns_token_and_one_solution_per_pair():
    token, solutions = solve_payload(
        {"token": "t", "challenge": {"c": 2, "s": 8, "d": 1}}
    )
    assert token == "t"
    assert len(solutions) == 2
    pairs = challenge_pairs({"c": 2, "s": 8, "d": 1}, "t")
    for (salt, target), nonce in zip(pairs, solutions):
        assert (
            hashlib.sha256(salt.encode() + str(nonce).encode())
            .hexdigest()
            .startswith(target)
        )


# -- process pool preference, thread fallback and CaptchaError -------------


def test_solve_nonce_raises_captcha_error_not_a_bare_runtime_error():
    from vasl.errors import CaptchaError

    with pytest.raises(CaptchaError):
        solve_nonce("salt", "0" * 64, max_nonce=5)


def test_workers_use_a_process_pool_and_cap_the_pool_size(monkeypatch):
    used = []

    class RecordingPool:
        def __init__(self, max_workers=None):
            used.append(max_workers)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def map(self, function, pairs):
            return [function(pair) for pair in pairs]

    monkeypatch.setattr("vasl.captcha.ProcessPoolExecutor", RecordingPool)
    token, solutions = solve_payload(
        {"token": "t", "challenge": {"c": 2, "s": 8, "d": 1}}, workers=99
    )

    assert token == "t"
    assert used == [16]
    assert len(solutions) == 2


def test_workers_fall_back_to_threads_when_processes_are_unavailable(monkeypatch):
    def broken(*args, **kwargs):
        raise OSError("process creation is not permitted")

    monkeypatch.setattr("vasl.captcha.ProcessPoolExecutor", broken)
    token, solutions = solve_payload(
        {"token": "t", "challenge": {"c": 2, "s": 8, "d": 1}}, workers=2
    )

    assert token == "t"
    pairs = challenge_pairs({"c": 2, "s": 8, "d": 1}, "t")
    for (salt, target), nonce in zip(pairs, solutions):
        assert (
            hashlib.sha256(salt.encode() + str(nonce).encode())
            .hexdigest()
            .startswith(target)
        )


def test_solve_captcha_raises_captcha_error_when_the_challenge_fails():
    from vasl.errors import CaptchaError

    class FailingTransport:
        def post(self, *args, **kwargs):
            from vasl.errors import APIError

            raise APIError("blocked")

        def close(self):
            pass

    from vasl.captcha import solve_captcha

    with pytest.raises(CaptchaError):
        solve_captcha(transport=FailingTransport())
