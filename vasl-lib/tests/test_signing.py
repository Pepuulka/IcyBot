import hashlib
import hmac

from vasl.signing import (
    build_query,
    canonical_query,
    path_with_query,
    sign_headers,
    split_key,
)


def test_canonical_query_sorts_by_name_then_value():
    assert canonical_query("/api/v1/vasls?b=2&a=1") == "/api/v1/vasls?a=1&b=2"


def test_canonical_query_omits_question_mark_when_empty():
    assert canonical_query("/api/v1/me") == "/api/v1/me"


def test_canonical_query_uses_rfc3986_encoding():
    assert canonical_query("/api/v1/x?a b=1&c=2/3") == "/api/v1/x?a%20b=1&c=2%2F3"


def test_build_query_handles_lists_booleans_and_none():
    query = build_query({"tags": ["b", "a"], "draft": True, "skip": None})
    assert query == "draft=true&tags=a&tags=b"


def test_path_with_query_merges_existing_query():
    assert path_with_query("/v1/x?z=1", {"a": "b c"}) == "/v1/x?a=b%20c&z=1"


def test_split_key():
    assert split_key("vsk_live_7f3a91c2_S3CR3T") == (
        "vsk_live_7f3a91c2",
        "S3CR3T",
    )
    assert split_key("nounderscore") == ("nounderscore", "")


def test_signature_equals_manual_hmac_over_six_line_base():
    body = b'{"name":"x"}'
    headers = sign_headers(
        "vsk_live_7f3a91c2",
        "S3CR3T",
        "POST",
        "/api/v1/vasls?draft=1",
        body,
        timestamp=1755648000,
        nonce="8Kx2mQ9vRt4wLp7Z",
    )
    base = "\n".join(
        [
            "v1",
            "POST",
            "/api/v1/vasls?draft=1",
            "1755648000",
            "8Kx2mQ9vRt4wLp7Z",
            hashlib.sha256(body).hexdigest(),
        ]
    )
    expected = "v1=" + hmac.new(b"S3CR3T", base.encode(), hashlib.sha256).hexdigest()

    assert headers["X-Vasl-Key"] == "vsk_live_7f3a91c2"
    assert headers["X-Vasl-Timestamp"] == "1755648000"
    assert headers["X-Vasl-Nonce"] == "8Kx2mQ9vRt4wLp7Z"
    assert headers["X-Vasl-Signature"] == expected


def test_signature_is_deterministic_for_fixed_timestamp_and_nonce():
    first = sign_headers("k", "s", "GET", "/api/v1/me", b"", timestamp=1, nonce="n")
    second = sign_headers("k", "s", "GET", "/api/v1/me", b"", timestamp=1, nonce="n")
    assert first == second


def test_get_requests_sign_sha256_of_empty_body():
    headers = sign_headers("k", "s", "GET", "/api/v1/me", b"", timestamp=1, nonce="n")
    base = "\n".join(
        ["v1", "GET", "/api/v1/me", "1", "n", hashlib.sha256(b"").hexdigest()]
    )
    expected = "v1=" + hmac.new(b"s", base.encode(), hashlib.sha256).hexdigest()
    assert headers["X-Vasl-Signature"] == expected


# -- absolute URLs, path encoding and key shapes (regressions) -------------


def test_path_with_query_preserves_absolute_urls():
    assert (
        path_with_query("https://api.example/api/v1/x?a=1", {"b": "2"})
        == "https://api.example/api/v1/x?a=1&b=2"
    )
    assert (
        path_with_query("https://api.example/api/v1/me")
        == "https://api.example/api/v1/me"
    )
    assert (
        path_with_query("http://localhost:8080/ping?z=1")
        == "http://localhost:8080/ping?z=1"
    )


def test_path_with_query_never_prefixes_a_slash_to_a_scheme():
    result = path_with_query("https://api.example/v1")
    assert not result.startswith("/")
    assert result.startswith("https://")


def test_canonical_path_percent_encodes_non_ascii_and_spaces():
    from urllib.parse import quote

    name = "محمد رضا شجریان"
    assert canonical_query("/music/artists/" + name) == (
        "/music/artists/" + quote(name, safe="")
    )
    assert "%20" in canonical_query("/x/a b")
    assert "%D9%85" in canonical_query("/x/م")


def test_canonical_path_keeps_encoded_slashes_inside_a_segment():
    assert canonical_query("/music/artists/AC%2FDC") == "/music/artists/AC%2FDC"
    assert canonical_query("/music/artists/AC%2fDC") == "/music/artists/AC%2FDC"


def test_canonical_query_canonicalises_absolute_url_query_and_path():
    assert canonical_query("https://h.example/x y?b=2&a=1") == (
        "https://h.example/x%20y?a=1&b=2"
    )


def test_quote_segment_encodes_slashes_and_non_ascii():
    from vasl.signing import quote_segment

    assert quote_segment("AC/DC") == "AC%2FDC"
    assert quote_segment("room/1") == "room%2F1"
    assert quote_segment("م") == "%D9%85"
    assert quote_segment(42) == "42"


def test_split_key_keeps_underscores_in_the_secret():
    assert split_key("vsk_live_7f3a91c2_S3CR3T_with_underscores") == (
        "vsk_live_7f3a91c2",
        "S3CR3T_with_underscores",
    )
    assert split_key("vsk_test_abc") == ("vsk_test_abc", "")
    assert split_key("vsk_live_abc_") == ("vsk_live_abc_", "")
    # Non-vsk keys keep the historical last-underscore split.
    assert split_key("legacy_key_value") == ("legacy_key", "value")


def test_signature_base_is_built_from_the_normalised_path():
    from vasl.signing import canonical_string

    base = canonical_string(
        "GET", "/api/v1/music/artists/AC%2FDC?q=x%20y", b"", "1", "n"
    )
    assert base.split("\n")[2] == "/api/v1/music/artists/AC%2FDC?q=x%20y"
