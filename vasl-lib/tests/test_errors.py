from conftest import FakeResponse

from vasl.errors import (
    AuthenticationError,
    PermissionDeniedError,
    RateLimitError,
    SessionExpiredError,
    SignatureError,
    UploadTooLargeError,
    ValidationError,
    error_from_response,
)


def test_dev_api_error_envelope_maps_to_rate_limit():
    response = FakeResponse(
        429,
        {
            "error": {
                "code": "rate_limit_exceeded",
                "message": "Too many requests",
                "message_fa": "درخواست بیش از حد",
                "request_id": "req_01",
                "doc_url": "https://vasl.social/developers#rate-limits",
            }
        },
        headers={"Retry-After": "7"},
    )
    error = error_from_response(response)
    assert isinstance(error, RateLimitError)
    assert error.status == 429
    assert error.code == "rate_limit_exceeded"
    assert error.retry_after == 7.0
    assert error.request_id == "req_01"
    assert "درخواست بیش از حد" in str(error)


def test_session_token_rejected_maps_to_session_expired():
    response = FakeResponse(
        401, {"error": {"code": "session_token_not_accepted", "message": "nope"}}
    )
    assert isinstance(error_from_response(response), SessionExpiredError)


def test_flat_session_api_error_maps_to_session_expired():
    response = FakeResponse(401, {"error": "INVALID_SESSION", "message": "dead"})
    error = error_from_response(response)
    assert isinstance(error, SessionExpiredError)
    assert error.code == "INVALID_SESSION"


def test_signature_codes_map_to_signature_error():
    response = FakeResponse(
        401, {"error": {"code": "signature_mismatch", "message": "bad signature"}}
    )
    assert isinstance(error_from_response(response), SignatureError)


def test_scope_missing_is_permission_denied():
    response = FakeResponse(
        403, {"error": {"code": "scope_missing", "message": "needs chat.bot"}}
    )
    assert isinstance(error_from_response(response), PermissionDeniedError)


def test_validation_and_upload_errors():
    assert isinstance(
        error_from_response(
            FakeResponse(400, {"error": {"code": "query_needs_anchor", "message": "x"}})
        ),
        ValidationError,
    )
    assert isinstance(
        error_from_response(
            FakeResponse(413, {"error": {"code": "upload_too_large", "message": "x"}})
        ),
        UploadTooLargeError,
    )


def test_double_escaped_persian_message_is_decoded():
    response = FakeResponse(
        401,
        {
            "error": "INVALID_TOKEN",
            "message": "\\u062a\\u0648\\u06a9\\u0646 \\u0627\\u0631\\u0627\\u0626\\u0647 \\u0646\\u0634\\u062f\\u0647 \\u0627\\u0633\\u062a",
        },
    )
    error = error_from_response(response)
    assert "توکن ارائه نشده است" in str(error)


def test_plain_401_without_code_is_authentication_error():
    response = FakeResponse(401, {"message": "unauthorized"})
    assert isinstance(error_from_response(response), AuthenticationError)


# -- message formatting, surrogate pairs and the captcha exception ---------


def test_error_string_has_no_space_before_the_code():
    from vasl.errors import VaslError

    error = VaslError("boom", status=429, code="rate_limit_exceeded")
    assert str(error) == "boom (HTTP 429, rate_limit_exceeded)"
    assert "429 ," not in str(error)


def test_error_string_without_a_code_keeps_the_http_status():
    from vasl.errors import VaslError

    assert str(VaslError("boom", status=500)) == "boom (HTTP 500)"


def test_error_string_appends_the_request_id():
    from vasl.errors import VaslError

    assert str(VaslError("boom", status=403, code="denied", request_id="req_1")) == (
        "boom (HTTP 403, denied) [request_id=req_1]"
    )


def test_surrogate_pair_escapes_become_a_real_character():
    # Double-escaped text: a literal backslash-u sequence, not a Python
    # surrogate escape (which would already be a character).
    escaped = chr(92) + "ud83d" + chr(92) + "ude00 ok"
    response = FakeResponse(400, {"error": {"code": "x", "message": escaped}})
    error = error_from_response(response)
    assert chr(0x1F600) + " ok" in str(error)
    assert chr(92) + "ud83d" not in str(error)


def test_unpaired_surrogate_does_not_crash_decoding():
    escaped = chr(92) + "ud83d lone"
    response = FakeResponse(400, {"error": {"code": "x", "message": escaped}})
    error = error_from_response(response)
    assert "lone" in str(error)


def test_captcha_error_is_both_a_vasl_error_and_a_runtime_error():
    from vasl import CaptchaError
    from vasl.errors import VaslError

    error = CaptchaError("no solution")
    assert isinstance(error, VaslError)
    assert isinstance(error, RuntimeError)
    assert str(error) == "no solution"
