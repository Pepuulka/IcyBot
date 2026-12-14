from __future__ import annotations

from vasl.utils import data_of, inject_stereo_fmtp, normalize_digits

SDP = "\n".join(
    [
        "v=0",
        "o=- 0 0 IN IP4 127.0.0.1",
        "s=-",
        "t=0 0",
        "m=audio 9 UDP/TLS/RTP/SAVPF 111 0 8",
        "a=rtpmap:111 opus/48000/2",
        "a=fmtp:111 minptime=10;useinbandfec=1;stereo=0",
        "a=rtpmap:0 PCMU/8000",
        "a=sendonly",
    ]
)


def test_data_of_unwraps_a_data_envelope_even_with_siblings():
    assert data_of({"data": {"id": 1}, "meta": {}, "extra": {}}) == {"id": 1}


def test_data_of_leaves_other_shapes_alone():
    assert data_of({"ok": True}) == {"ok": True}
    assert data_of({"data": None}) == {"data": None}
    assert data_of([1, 2]) == [1, 2]


def test_normalize_digits_maps_persian_and_arabic_indic_digits():
    assert normalize_digits("۱۲۳۴۵۶۷۸۹۰") == "1234567890"
    assert normalize_digits("٠١٢٣٤٥٦٧٨٩") == "0123456789"
    assert normalize_digits(".پخش ۳") == ".پخش 3"
    assert normalize_digits("plain 42") == "plain 42"


def test_inject_stereo_fmtp_replaces_owned_keys_without_duplicates():
    patched = inject_stereo_fmtp(SDP)
    fmtp = [line for line in patched.split("\n") if line.startswith("a=fmtp:111")][0]
    assert fmtp == (
        "a=fmtp:111 minptime=10;useinbandfec=1;stereo=1;sprop-stereo=1;"
        "maxaveragebitrate=256000"
    )
    params = fmtp.split(" ", 1)[1].split(";")
    assert params.count("stereo=1") == 1
    assert "stereo=0" not in fmtp
    # The PCMU line and everything outside the Opus fmtp stay untouched.
    assert "a=rtpmap:0 PCMU/8000" in patched
    assert patched.endswith("a=sendonly")


def test_inject_stereo_fmtp_is_idempotent():
    once = inject_stereo_fmtp(SDP)
    assert inject_stereo_fmtp(once) == once


def test_inject_stereo_fmtp_inserts_a_missing_fmtp_line():
    sdp = "\n".join(
        [
            "m=audio 9 UDP/TLS/RTP/SAVPF 111",
            "a=rtpmap:111 opus/48000/2",
        ]
    )
    patched = inject_stereo_fmtp(sdp)
    assert patched.split("\n") == [
        "m=audio 9 UDP/TLS/RTP/SAVPF 111",
        "a=rtpmap:111 opus/48000/2",
        "a=fmtp:111 minptime=10;stereo=1;sprop-stereo=1;maxaveragebitrate=256000",
    ]


def test_inject_stereo_fmtp_handles_crlf_and_multiple_opus_payloads():
    sdp = "\r\n".join(
        [
            "m=audio 9 UDP/TLS/RTP/SAVPF 111 112",
            "a=rtpmap:111 opus/48000/2",
            "a=rtpmap:112 opus/48000/2",
        ]
    )
    patched = inject_stereo_fmtp(sdp)
    assert "\r\n" in patched
    assert patched.count("a=fmtp:") == 2
    assert "a=fmtp:111 " in patched and "a=fmtp:112 " in patched


def test_inject_stereo_fmtp_leaves_a_non_opus_sdp_unchanged():
    sdp = "m=audio 9 RTP/AVP 0\r\na=rtpmap:0 PCMU/8000"
    assert inject_stereo_fmtp(sdp) == sdp
    assert inject_stereo_fmtp("") == ""


def test_parse_presign_reads_the_documented_developer_shape():
    from vasl.utils import parse_presign

    payload = {
        "data": {
            "upload": {"url": "https://s.example/put", "method": "PUT"},
            "storage_key": "vasls/1/a.mp3",
        }
    }
    url, key, public = parse_presign(payload)
    assert url == "https://s.example/put"
    assert key == "vasls/1/a.mp3"
    assert public is None
