"""Parser tests using checked-in audio encoded by real external encoders.

The fixtures in tests/fixtures/audio were generated with FFmpeg 8.1.2 using
libmp3lame (5.2 s and 5.3 s, CBR 64 kbps mono), libopus (5.2 s and 5.3 s at
16 kbps mono, 0.5 s at 160 kbps mono, and 1 s with a 65,100-byte comment) and
libvorbis (5.2 s and 5.3 s at q -1 mono, and 1 s with a 65,100-byte comment).
Decoded sample counts were cross-checked with PyAV 18.1.1; the tests do not
invoke FFmpeg or PyAV. The CRC-protected Xing edge case and the LAME tag-CRC
variant are derived from the checked-in libmp3lame fixture.
"""

from __future__ import annotations

import struct
from fractions import Fraction
from pathlib import Path

import pytest

from mockcord.backend.audio import (
    AudioParseError,
    parse_mp3,
    parse_ogg,
    validate_soundboard_audio,
)

_FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "audio"


def _fixture(name: str) -> bytes:
    return (_FIXTURE_DIR / name).read_bytes()


MP3_5_2 = _fixture("libmp3lame-5.2s-cbr64-mono.mp3")
MP3_5_3 = _fixture("libmp3lame-5.3s-cbr64-mono.mp3")
OPUS_5_2 = _fixture("libopus-5.2s-16k-mono.ogg")
OPUS_5_3 = _fixture("libopus-5.3s-16k-mono.ogg")
VORBIS_5_2 = _fixture("libvorbis-5.2s-q-1-mono.ogg")
VORBIS_5_3 = _fixture("libvorbis-5.3s-q-1-mono.ogg")
OPUS_160K = _fixture("libopus-0.5s-160k-mono.ogg")
OPUS_BIG_COMMENT = _fixture("libopus-1s-bigcomment.ogg")
VORBIS_BIG_COMMENT = _fixture("libvorbis-1s-bigcomment.ogg")


def _ogg_crc_table() -> tuple[int, ...]:
    table = []
    for index in range(256):
        value = index << 24
        for _ in range(8):
            if value & 0x80000000:
                value = ((value << 1) ^ 0x04C11DB7) & 0xFFFFFFFF
            else:
                value = (value << 1) & 0xFFFFFFFF
        table.append(value)
    return tuple(table)


_OGG_CRC_TABLE = _ogg_crc_table()


def _ogg_crc(data: bytearray) -> int:
    crc = 0
    for byte in data:
        crc = ((crc << 8) & 0xFFFFFFFF) ^ _OGG_CRC_TABLE[((crc >> 24) ^ byte) & 0xFF]
    return crc


def _ogg_page_from_segments(
    segments: list[int],
    payload: bytes,
    *,
    sequence: int,
    granule: int = 0,
    header_type: int = 0,
    serial: int = 0x1234,
) -> bytes:
    page = bytearray(
        b"OggS"
        + bytes([0, header_type])
        + struct.pack("<qII", granule, serial, sequence)
        + b"\x00\x00\x00\x00"
        + bytes([len(segments)])
        + bytes(segments)
        + payload
    )
    page[22:26] = struct.pack("<I", _ogg_crc(page))
    return bytes(page)


def _ogg_page(
    packets: list[bytes],
    *,
    sequence: int,
    granule: int = 0,
    header_type: int = 0,
    serial: int = 0x1234,
) -> bytes:
    segments: list[int] = []
    payload = bytearray()
    for packet in packets:
        payload.extend(packet)
        remaining = len(packet)
        while remaining >= 255:
            segments.append(255)
            remaining -= 255
        segments.append(remaining)
    return _ogg_page_from_segments(
        segments,
        bytes(payload),
        sequence=sequence,
        granule=granule,
        header_type=header_type,
        serial=serial,
    )


def _ogg_packets(data: bytes) -> list[bytes]:
    packets: list[bytes] = []
    current = bytearray()
    position = 0
    while position < len(data):
        assert data[position : position + 4] == b"OggS"
        segment_count = data[position + 26]
        table = data[position + 27 : position + 27 + segment_count]
        header_end = position + 27 + segment_count
        page_end = header_end + sum(table)
        offset = header_end
        for segment in table:
            current.extend(data[offset : offset + segment])
            offset += segment
            if segment < 255:
                packets.append(bytes(current))
                current.clear()
        position = page_end
    assert not current
    return packets


OPUS_HEAD, OPUS_TAGS, OPUS_AUDIO = _ogg_packets(OPUS_5_2)[:3]
VORBIS_IDENTIFICATION, VORBIS_COMMENT, VORBIS_SETUP, VORBIS_AUDIO = _ogg_packets(VORBIS_5_2)[:4]


def _lame_crc16(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc & 0xFFFF


def _first_mp3_frame_length(data: bytes) -> int:
    b1, b2 = data[1], data[2]
    assert b1 & 0xFE == 0xFA and b2 >> 4 == 5
    padding = (b2 >> 1) & 1
    return 144 * 64_000 // 44_100 + padding


def _info_tag_start(frame: bytes) -> int:
    marker = frame.index(b"Info")
    flags = int.from_bytes(frame[marker + 4 : marker + 8], "big")
    cursor = marker + 8
    for flag, size in ((1, 4), (2, 4), (4, 100), (8, 4)):
        if flags & flag:
            cursor += size
    return cursor


def _mp3_layer3_crc16(header: bytes, side_info: bytes, *, mono: bool) -> int:
    bits = [(header[2] >> shift) & 1 for shift in range(7, -1, -1)]
    bits += [(header[3] >> shift) & 1 for shift in range(7, -1, -1)]
    side_bits = [(byte >> shift) & 1 for byte in side_info for shift in range(7, -1, -1)]
    bits += side_bits[: 135 if mono else 256]
    crc = 0xFFFF
    for bit in bits:
        feedback = ((crc >> 15) & 1) ^ bit
        crc = (crc << 1) & 0xFFFF
        if feedback:
            crc ^= 0x8005
    return crc


def _crc_protected_xing_mp3(data: bytes) -> bytes:
    frame_length = _first_mp3_frame_length(data)
    frame = data[:frame_length]
    tag_start = _info_tag_start(frame)
    header = bytearray(frame[:4])
    header[1] &= 0xFE
    protected = bytearray(header) + b"\x00\x00" + frame[4:-2]
    protected[4:6] = struct.pack(">H", _mp3_layer3_crc16(bytes(header), bytes(frame[4:21]), mono=True))
    crc_offset = tag_start + 2 + 34
    protected[crc_offset : crc_offset + 2] = b"\x00\x00"
    crc = _lame_crc16(bytes(protected[:190]))
    protected[crc_offset : crc_offset + 2] = struct.pack(">H", crc)
    return bytes(protected) + data[frame_length:]


def _lame_legacy_crc_xing_mp3(data: bytes) -> bytes:
    frame_length = _first_mp3_frame_length(data)
    frame = data[:frame_length]
    tag_start = _info_tag_start(frame)
    header = bytearray(frame[:4])
    header[1] &= 0xFE
    protected = bytearray(header) + b"\x00\x00" + frame[4:19] + frame[21:]
    mp3_crc = _mp3_layer3_crc16(bytes(header), bytes(protected[6:23]), mono=True)
    protected[4:6] = struct.pack(">H", mp3_crc)
    protected[tag_start : tag_start + 9] = b"LAME3.100"
    crc = _lame_crc16(bytes(protected[: tag_start + 34]))
    protected[tag_start + 34 : tag_start + 36] = struct.pack(">H", crc)
    return bytes(protected) + data[frame_length:]


def _ape_item(key: str, value: bytes, flags: int = 0) -> bytes:
    return struct.pack("<II", len(value), flags) + key.encode("ascii") + b"\x00" + value


def _ape_tag(*, items: list[bytes], with_header: bool = True) -> bytes:
    data = b"".join(items)
    tag_size = len(data) + 32
    footer_flags = (1 << 31) if with_header else 0
    footer = b"APETAGEX" + struct.pack("<IIII", 2000, tag_size, len(items), footer_flags) + b"\x00" * 8
    if not with_header:
        return data + footer
    header_flags = footer_flags | (1 << 29)
    header = b"APETAGEX" + struct.pack("<IIII", 2000, tag_size, len(items), header_flags) + b"\x00" * 8
    return header + data + footer


def _id3v2_4_tag_with_footer() -> bytes:
    frame = b"TIT2" + bytes([0, 0, 0, 2]) + b"\x00\x00" + b"\x03x"
    size = len(frame)
    size_bytes = bytes([(size >> 21) & 0x7F, (size >> 14) & 0x7F, (size >> 7) & 0x7F, size & 0x7F])
    flags = 0x10
    header = b"ID3" + bytes([4, 0, flags]) + size_bytes
    footer = b"3DI" + header[3:]
    return header + frame + footer


ID3V1 = b"TAG" + b"\x00" * 125


@pytest.mark.parametrize(
    ("data", "mime"),
    [
        (MP3_5_2, "audio/mpeg"),
        (OPUS_5_2, "audio/ogg"),
        (VORBIS_5_2, "audio/ogg"),
    ],
    ids=("mp3-5.2s-cbr64-mono", "opus-5.2s-16k-mono", "vorbis-5.2s-q-1-mono"),
)
def test_real_encoder_vectors_at_the_5_2_second_limit(data: bytes, mime: str) -> None:
    assert validate_soundboard_audio(data, mime) == Fraction(26, 5)
    assert validate_soundboard_audio(data) == Fraction(26, 5)


@pytest.mark.parametrize(
    ("data", "parse", "mime"),
    [
        (MP3_5_3, parse_mp3, "audio/mpeg"),
        (OPUS_5_3, parse_ogg, "audio/ogg"),
        (VORBIS_5_3, parse_ogg, "audio/ogg"),
    ],
    ids=("mp3-5.3s-cbr64-mono", "opus-5.3s-16k-mono", "vorbis-5.3s-q-1-mono"),
)
def test_real_encoder_vectors_over_limit_expose_gapless_duration(data: bytes, parse, mime: str) -> None:
    assert parse(data) == Fraction(53, 10)
    with pytest.raises(AudioParseError, match="exceeds"):
        validate_soundboard_audio(data, mime)


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (OPUS_BIG_COMMENT, Fraction(1)),
        (VORBIS_BIG_COMMENT, Fraction(1)),
        (OPUS_160K, Fraction(1, 2)),
    ],
    ids=("opus-1s-bigcomment", "vorbis-1s-bigcomment", "opus-0.5s-160k-mono"),
)
def test_real_ogg_headers_spanning_pages_are_parsed(data: bytes, expected: Fraction) -> None:
    assert parse_ogg(data) == expected
    assert validate_soundboard_audio(data, "audio/ogg") == expected


def test_mime_mismatch_is_rejected_for_real_vectors() -> None:
    with pytest.raises(AudioParseError):
        validate_soundboard_audio(OPUS_5_2, "audio/mpeg")
    with pytest.raises(AudioParseError):
        validate_soundboard_audio(MP3_5_2, "audio/ogg")


def test_mp3_xing_offset_accounts_for_error_protection_crc() -> None:
    protected = _crc_protected_xing_mp3(MP3_5_2)
    frame_length = _first_mp3_frame_length(protected)
    assert protected[1] & 1 == 0
    assert _info_tag_start(protected[:frame_length]) == _info_tag_start(MP3_5_2[:frame_length]) + 2
    assert parse_mp3(protected) == Fraction(26, 5)
    assert validate_soundboard_audio(protected, "audio/mpeg") == Fraction(26, 5)


def test_mp3_lame_legacy_crc_protected_xing_offset_is_accepted() -> None:
    legacy = _lame_legacy_crc_xing_mp3(MP3_5_2)
    frame_length = _first_mp3_frame_length(legacy)
    assert legacy[1] & 1 == 0
    assert legacy[21:25] == b"Info"
    assert _info_tag_start(legacy[:frame_length]) == 141
    assert parse_mp3(legacy) == Fraction(26, 5)
    assert validate_soundboard_audio(legacy, "audio/mpeg") == Fraction(26, 5)


def test_mp3_lame_crc_variant_is_accepted() -> None:
    frame_length = _first_mp3_frame_length(MP3_5_2)
    modified = bytearray(MP3_5_2)
    tag_start = _info_tag_start(MP3_5_2[:frame_length])
    modified[tag_start : tag_start + 9] = b"LAME3.100"
    crc = _lame_crc16(bytes(modified[: tag_start + 34]))
    modified[tag_start + 34 : tag_start + 36] = struct.pack(">H", crc)
    assert parse_mp3(bytes(modified)) == Fraction(26, 5)
    assert validate_soundboard_audio(bytes(modified), "audio/mpeg") == Fraction(26, 5)


def test_mp3_invalid_lame_crc_is_not_trusted() -> None:
    frame_length = _first_mp3_frame_length(MP3_5_2)
    modified = bytearray(MP3_5_2)
    tag_start = _info_tag_start(MP3_5_2[:frame_length])
    modified[tag_start + 21 : tag_start + 24] = b"\x00\x00\x00"
    assert parse_mp3(bytes(modified)) == Fraction(201 * 1152, 44_100)
    with pytest.raises(AudioParseError, match="exceeds"):
        validate_soundboard_audio(bytes(modified), "audio/mpeg")


def test_mp3_valid_trailing_tags_are_ignored() -> None:
    ape_with_header = _ape_tag(items=[_ape_item("Title", b"sound")])
    ape_without_header = _ape_tag(items=[_ape_item("Title", b"sound")], with_header=False)
    id3v2 = _id3v2_4_tag_with_footer()
    cases = [
        MP3_5_2 + ape_with_header,
        MP3_5_2 + ape_without_header,
        MP3_5_2 + id3v2,
        MP3_5_2 + ape_with_header + ID3V1,
        MP3_5_2 + ID3V1 + ape_with_header,
        id3v2 + MP3_5_2,
    ]
    for data in cases:
        assert parse_mp3(data) == Fraction(26, 5)
        assert validate_soundboard_audio(data, "audio/mpeg") == Fraction(26, 5)


def test_mp3_invalid_trailing_tags_are_rejected() -> None:
    bad_ape = bytearray(_ape_tag(items=[_ape_item("Title", b"sound")]))
    bad_ape[-20:-16] = struct.pack("<I", 1_000_000)
    with pytest.raises(AudioParseError):
        parse_mp3(MP3_5_2 + bytes(bad_ape))
    bad_id3v2 = bytearray(_id3v2_4_tag_with_footer())
    bad_id3v2[-4:-1] = b"\x00\x00\x01"
    with pytest.raises(AudioParseError):
        parse_mp3(MP3_5_2 + bytes(bad_id3v2))
    with pytest.raises(AudioParseError):
        parse_mp3(MP3_5_2 + b"junk")


def test_mp3_free_format_is_documented_unsupported() -> None:
    with pytest.raises(AudioParseError, match="free-format"):
        parse_mp3(b"\xff\xfb\x00\x00" + b"\x00" * 100)


@pytest.mark.parametrize("granule", [0, 123_456])
def test_ogg_rejects_opus_identification_only_page(granule: int) -> None:
    data = _ogg_page([OPUS_HEAD], sequence=0, granule=granule, header_type=0x06)
    with pytest.raises(AudioParseError):
        parse_ogg(data)


@pytest.mark.parametrize("granule", [0, 229_320])
def test_ogg_rejects_vorbis_identification_only_page(granule: int) -> None:
    data = _ogg_page([VORBIS_IDENTIFICATION], sequence=0, granule=granule, header_type=0x06)
    with pytest.raises(AudioParseError):
        parse_ogg(data)


def test_ogg_rejects_opus_without_opus_tags() -> None:
    data = _ogg_page([OPUS_HEAD], sequence=0, granule=0, header_type=0x02) + _ogg_page(
        [OPUS_AUDIO], sequence=1, granule=249_912, header_type=0x04
    )
    with pytest.raises(AudioParseError, match="OpusTags"):
        parse_ogg(data)


def test_ogg_rejects_opus_headers_without_audio_packets() -> None:
    data = _ogg_page([OPUS_HEAD], sequence=0, granule=0, header_type=0x02) + _ogg_page(
        [OPUS_TAGS], sequence=1, granule=0, header_type=0x04
    )
    with pytest.raises(AudioParseError, match="no audio"):
        parse_ogg(data)


def test_ogg_rejects_vorbis_headers_without_audio_packets() -> None:
    data = _ogg_page([VORBIS_IDENTIFICATION], sequence=0, granule=0, header_type=0x02) + _ogg_page(
        [VORBIS_COMMENT, VORBIS_SETUP], sequence=1, granule=0, header_type=0x04
    )
    with pytest.raises(AudioParseError, match="no audio"):
        parse_ogg(data)


def test_ogg_rejects_vorbis_missing_setup_header() -> None:
    data = _ogg_page([VORBIS_IDENTIFICATION], sequence=0, granule=0, header_type=0x02) + _ogg_page(
        [VORBIS_COMMENT], sequence=1, granule=0, header_type=0x04
    )
    with pytest.raises(AudioParseError, match="Vorbis"):
        parse_ogg(data)


def test_ogg_rejects_malformed_codec_headers() -> None:
    bad_opus_tags = b"OpusTags" + struct.pack("<I", 1000) + b"x"
    opus_data = _ogg_page([OPUS_HEAD], sequence=0, granule=0, header_type=0x02) + _ogg_page(
        [bad_opus_tags], sequence=1, granule=0, header_type=0x04
    )
    with pytest.raises(AudioParseError, match="OpusTags"):
        parse_ogg(opus_data)
    bad_comment = b"\x03vorbis" + struct.pack("<I", 0) + struct.pack("<I", 0) + b"\x00"
    vorbis_comment_data = _ogg_page(
        [VORBIS_IDENTIFICATION], sequence=0, granule=0, header_type=0x02
    ) + _ogg_page([bad_comment, VORBIS_SETUP], sequence=1, granule=0, header_type=0x04)
    with pytest.raises(AudioParseError, match="framing"):
        parse_ogg(vorbis_comment_data)
    bad_setup = b"\x04vorbis" + b"\x00" * 8
    vorbis_setup_data = _ogg_page(
        [VORBIS_IDENTIFICATION], sequence=0, granule=0, header_type=0x02
    ) + _ogg_page([VORBIS_COMMENT, bad_setup], sequence=1, granule=0, header_type=0x04)
    with pytest.raises(AudioParseError, match="setup"):
        parse_ogg(vorbis_setup_data)


def test_ogg_rejects_nonzero_header_granule_with_audio() -> None:
    data = (
        _ogg_page([OPUS_HEAD], sequence=0, granule=1, header_type=0x02)
        + _ogg_page([OPUS_TAGS], sequence=1, granule=0)
        + _ogg_page([OPUS_AUDIO], sequence=2, granule=249_912, header_type=0x04)
    )
    with pytest.raises(AudioParseError, match="granule"):
        parse_ogg(data)


def test_ogg_requires_identification_header_alone_on_first_page() -> None:
    data = _ogg_page([OPUS_HEAD, OPUS_TAGS], sequence=0, granule=0, header_type=0x02) + _ogg_page(
        [OPUS_AUDIO], sequence=1, granule=249_912, header_type=0x04
    )
    with pytest.raises(AudioParseError, match="initial"):
        parse_ogg(data)


def test_ogg_synthetic_pages_with_real_packets_are_accepted() -> None:
    data = (
        _ogg_page([OPUS_HEAD], sequence=0, granule=0, header_type=0x02)
        + _ogg_page([OPUS_TAGS], sequence=1, granule=0)
        + _ogg_page([OPUS_AUDIO], sequence=2, granule=249_912, header_type=0x04)
    )
    assert parse_ogg(data) == Fraction(26, 5)


def _continued_opus_audio(include_continuation_flag: bool = True) -> bytes:
    packets = _ogg_packets(OPUS_160K)
    head, tags = packets[0], packets[1]
    audio_packets = packets[2:]
    audio = audio_packets[0]
    assert len(audio) > 510
    first_part = audio[:510]
    second_part = audio[510:]
    segments: list[int] = []
    payload = bytearray(second_part)

    def add_packet(packet: bytes) -> None:
        remaining = len(packet)
        while remaining >= 255:
            segments.append(255)
            remaining -= 255
        segments.append(remaining)

    add_packet(second_part)
    for packet in audio_packets[1:]:
        payload.extend(packet)
        add_packet(packet)
    page_type = 0x05 if include_continuation_flag else 0x04
    return (
        _ogg_page([head], sequence=0, granule=0, header_type=0x02)
        + _ogg_page([tags], sequence=1, granule=0)
        + _ogg_page_from_segments([255, 255], first_part, sequence=2, granule=-1, header_type=0)
        + _ogg_page_from_segments(segments, bytes(payload), sequence=3, granule=24_312, header_type=page_type)
    )


def test_ogg_audio_packet_continuation_across_pages() -> None:
    assert parse_ogg(_continued_opus_audio()) == Fraction(1, 2)


def test_ogg_rejects_missing_continuation_flag() -> None:
    with pytest.raises(AudioParseError, match="continuation"):
        parse_ogg(_continued_opus_audio(include_continuation_flag=False))
