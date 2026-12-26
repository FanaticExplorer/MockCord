"""Offline duration parsing for supported soundboard audio uploads.

The parser estimates decoded PCM duration without invoking a decoder.
MP3 duration is the frame count minus a leading Xing/Info metadata frame,
minus encoder delay and padding when that frame carries a CRC-verified,
LAME-compatible gapless tag (both LAME and FFmpeg tag-CRC variants are
recognized).  Discord's server-side duration interpretation is not publicly
specified; these rules match gapless decoder output for the real encoder
fixtures used by the tests, and the upload cap remains 5.2 seconds.

Ogg parsing checks page checksums, sequencing, continuation, codec
identification and comment/setup headers, and requires at least one complete
non-empty audio packet.  Duration comes from the final granule position.
The Vorbis setup packet is checked for its header signature, not fully parsed.
Free-format MP3 frames (bitrate index 0), leading APE tags, and trailing
ID3v2 tags without a footer are not supported.
"""

from __future__ import annotations

from fractions import Fraction

MAX_SOUNDBOARD_DURATION = Fraction(26, 5)

_MPEG1_BITRATES = {
    3: (0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448),
    2: (0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384),
    1: (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
}
_MPEG2_BITRATES = {
    3: (0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256),
    2: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
    1: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
}
_SAMPLE_RATES = {
    3: (44100, 48000, 32000),
    2: (22050, 24000, 16000),
    0: (11025, 12000, 8000),
}

_APE_HAS_HEADER = 1 << 31
_APE_HAS_NO_FOOTER = 1 << 30
_APE_IS_HEADER = 1 << 29


class AudioParseError(ValueError):
    pass


def _ogg_crc_table() -> tuple[int, ...]:
    table: list[int] = []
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


def _skip_id3v2(data: bytes) -> int:
    position = 0
    while data[position : position + 3] == b"ID3":
        if position + 10 > len(data):
            raise AudioParseError("truncated ID3v2 header")
        major = data[position + 3]
        minor = data[position + 4]
        flags = data[position + 5]
        size_bytes = data[position + 6 : position + 10]
        if major not in (2, 3, 4) or minor == 0xFF or any(byte & 0x80 for byte in size_bytes):
            raise AudioParseError("invalid ID3v2 header")
        size = (size_bytes[0] << 21) | (size_bytes[1] << 14) | (size_bytes[2] << 7) | size_bytes[3]
        total = 10 + size
        if major == 4 and flags & 0x10:
            footer_start = position + total
            footer_end = footer_start + 10
            if footer_end > len(data):
                raise AudioParseError("truncated ID3v2 footer")
            footer = data[footer_start:footer_end]
            if (
                footer[:3] != b"3DI"
                or footer[3:5] != data[position + 3 : position + 5]
                or footer[5] != flags
                or footer[6:10] != size_bytes
            ):
                raise AudioParseError("invalid ID3v2 footer")
            total += 10
        if position + total > len(data):
            raise AudioParseError("truncated ID3v2 tag")
        position += total
    return position


def _apev2_start(data: bytes, end: int) -> int:
    if end < 32 or data[end - 32 : end - 24] != b"APETAGEX":
        raise AudioParseError("invalid APEv2 footer")
    footer = data[end - 32 : end]
    version = int.from_bytes(footer[8:12], "little")
    tag_size = int.from_bytes(footer[12:16], "little")
    item_count = int.from_bytes(footer[16:20], "little")
    flags = int.from_bytes(footer[20:24], "little")
    if version != 2000:
        raise AudioParseError("unsupported APEv2 tag version")
    if flags & _APE_HAS_NO_FOOTER or flags & _APE_IS_HEADER:
        raise AudioParseError("invalid APEv2 footer flags")
    if tag_size < 32 or tag_size > end:
        raise AudioParseError("invalid APEv2 tag size")
    items_start = end - tag_size
    items_end = end - 32
    if flags & _APE_HAS_HEADER:
        total_start = items_start - 32
        if total_start < 0:
            raise AudioParseError("invalid APEv2 header position")
        header = data[total_start:items_start]
        if (
            header[:8] != b"APETAGEX"
            or int.from_bytes(header[8:12], "little") != version
            or int.from_bytes(header[12:16], "little") != tag_size
            or int.from_bytes(header[16:20], "little") != item_count
        ):
            raise AudioParseError("invalid APEv2 header")
        header_flags = int.from_bytes(header[20:24], "little")
        if not header_flags & _APE_HAS_HEADER or not header_flags & _APE_IS_HEADER:
            raise AudioParseError("invalid APEv2 header flags")
        if header_flags & _APE_HAS_NO_FOOTER:
            raise AudioParseError("invalid APEv2 header flags")
    else:
        total_start = items_start
    offset = items_start
    for _ in range(item_count):
        if offset + 8 > items_end:
            raise AudioParseError("truncated APEv2 item")
        value_size = int.from_bytes(data[offset : offset + 4], "little")
        item_flags = int.from_bytes(data[offset + 4 : offset + 8], "little")
        offset += 8
        if (item_flags >> 1) & 0x03 == 0x03:
            raise AudioParseError("invalid APEv2 item type")
        terminator = data.find(b"\x00", offset, items_end)
        if terminator < 0:
            raise AudioParseError("unterminated APEv2 item key")
        key = data[offset:terminator]
        if not 2 <= len(key) <= 255 or any(byte < 0x20 or byte > 0x7E for byte in key):
            raise AudioParseError("invalid APEv2 item key")
        offset = terminator + 1
        if value_size > items_end - offset:
            raise AudioParseError("truncated APEv2 item value")
        offset += value_size
    return total_start


def _trailing_id3v2_start(data: bytes, end: int) -> int:
    if end < 20:
        raise AudioParseError("truncated ID3v2 footer")
    footer = data[end - 10 : end]
    major = footer[3]
    minor = footer[4]
    flags = footer[5]
    size_bytes = footer[6:10]
    if footer[:3] != b"3DI" or major != 4 or minor == 0xFF or any(byte & 0x80 for byte in size_bytes):
        raise AudioParseError("invalid trailing ID3v2 footer")
    size = (size_bytes[0] << 21) | (size_bytes[1] << 14) | (size_bytes[2] << 7) | size_bytes[3]
    total = 10 + size + 10
    start = end - total
    if start < 0:
        raise AudioParseError("truncated trailing ID3v2 tag")
    header = data[start : start + 10]
    if header[:3] != b"ID3" or header[3:10] != footer[3:10] or not flags & 0x10:
        raise AudioParseError("invalid trailing ID3v2 tag")
    return start


def _strip_trailing_tags(data: bytes) -> int:
    end = len(data)
    while True:
        if end >= 128 and data[end - 128 : end - 125] == b"TAG":
            end -= 128
            continue
        if end >= 32 and data[end - 32 : end - 24] == b"APETAGEX":
            end = _apev2_start(data, end)
            continue
        if end >= 10 and data[end - 10 : end - 7] == b"3DI":
            end = _trailing_id3v2_start(data, end)
            continue
        return end


def _mp3_header(data: bytes, position: int, end: int) -> tuple[int, int, int, int, int, int, bool]:
    if position + 4 > end:
        raise AudioParseError("truncated MP3 frame header")
    b0, b1, b2, b3 = data[position : position + 4]
    if b0 != 0xFF or (b1 & 0xE0) != 0xE0:
        raise AudioParseError("invalid MP3 frame sync")
    version = (b1 >> 3) & 0x03
    layer = (b1 >> 1) & 0x03
    if version == 1 or layer == 0:
        raise AudioParseError("invalid MP3 version or layer")
    bitrate_index = b2 >> 4
    sample_rate_index = (b2 >> 2) & 0x03
    if bitrate_index == 0:
        raise AudioParseError("free-format MP3 is unsupported")
    if bitrate_index == 15 or sample_rate_index == 3:
        raise AudioParseError("invalid MP3 bitrate or sample rate")
    table = _MPEG1_BITRATES if version == 3 else _MPEG2_BITRATES
    bitrate = table[layer][bitrate_index] * 1000
    sample_rate = _SAMPLE_RATES[version][sample_rate_index]
    padding = (b2 >> 1) & 0x01
    channel_mode = b3 >> 6
    has_crc = not (b1 & 0x01)
    return version, layer, bitrate, sample_rate, padding, channel_mode, has_crc


def _mp3_frame(version: int, layer: int, bitrate: int, sample_rate: int, padding: int) -> tuple[int, int]:
    if layer == 3:
        frame_length = (12 * bitrate // sample_rate + padding) * 4
        samples = 384
    else:
        coefficient = 72 if layer == 1 and version != 3 else 144
        frame_length = coefficient * bitrate // sample_rate + padding
        samples = 1152 if layer == 2 or version == 3 else 576
    return frame_length, samples


def _mp3_xing_offset(version: int, layer: int, channel_mode: int, has_crc: bool) -> int | None:
    if layer != 1:
        return None
    mono = channel_mode == 3
    if version == 3:
        side_info = 17 if mono else 32
    else:
        side_info = 9 if mono else 17
    return 4 + (2 if has_crc else 0) + side_info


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


def _mp3_lame_gapless(
    data: bytes, frame_start: int, frame_length: int, tag_start: int
) -> tuple[int, int] | None:
    if tag_start + 36 > frame_start + frame_length:
        return None
    tag = data[tag_start : tag_start + 36]
    encoder = tag[:9]
    if not encoder.startswith((b"LAME", b"Lavc", b"Lavf")):
        return None
    stored_crc = int.from_bytes(tag[34:36], "big")
    lame_crc = _lame_crc16(data[frame_start : tag_start + 34])
    ffmpeg_buffer = bytearray(190)
    available = min(frame_length, 190)
    ffmpeg_buffer[:available] = data[frame_start : frame_start + available]
    crc_offset = tag_start + 34 - frame_start
    zero_start = max(crc_offset, 0)
    zero_end = min(crc_offset + 2, 190)
    if zero_start < zero_end:
        ffmpeg_buffer[zero_start:zero_end] = b"\x00" * (zero_end - zero_start)
    ffmpeg_crc = _lame_crc16(bytes(ffmpeg_buffer))
    if stored_crc not in (lame_crc, ffmpeg_crc):
        return None
    value = int.from_bytes(tag[21:24], "big")
    return value >> 12, value & 0xFFF


def _mp3_metadata(
    data: bytes, position: int, frame_length: int, xing_offsets: tuple[int, ...]
) -> tuple[bool, tuple[int, int] | None]:
    if not xing_offsets:
        return False, None
    frame_end = position + frame_length
    marker_offset: int | None = None
    for candidate in xing_offsets:
        if candidate + 4 <= frame_length and data[position + candidate : position + candidate + 4] in (
            b"Xing",
            b"Info",
        ):
            marker_offset = candidate
            break
    if marker_offset is None:
        if frame_length >= 40 and data[position + 36 : position + 40] == b"VBRI":
            return True, None
        return False, None
    flags_position = position + marker_offset + 4
    if flags_position + 4 > frame_end:
        return True, None
    flags = int.from_bytes(data[flags_position : flags_position + 4], "big")
    cursor = flags_position + 4
    for flag, size in ((1, 4), (2, 4), (4, 100), (8, 4)):
        if flags & flag:
            cursor += size
            if cursor > frame_end:
                return True, None
    if cursor + 36 <= frame_end:
        return True, _mp3_lame_gapless(data, position, frame_length, cursor)
    return True, None


def parse_mp3(data: bytes) -> Fraction:
    position = _skip_id3v2(data)
    audio_end = _strip_trailing_tags(data)
    if position > audio_end:
        raise AudioParseError("MP3 tags overlap")
    frame_count = 0
    metadata_frames = 0
    sample_rate = 0
    samples_per_frame = 0
    signature: tuple[int, int, int, int] | None = None
    gapless: tuple[int, int] | None = None
    while position < audio_end:
        version, layer, bitrate, rate, padding, channel_mode, has_crc = _mp3_header(data, position, audio_end)
        frame_length, samples = _mp3_frame(version, layer, bitrate, rate, padding)
        if frame_length < 4 or position + frame_length > audio_end:
            raise AudioParseError("truncated MP3 frame")
        frame_signature = (version, layer, rate, samples)
        if signature is None:
            signature = frame_signature
            sample_rate = rate
            samples_per_frame = samples
            xing_offset = _mp3_xing_offset(version, layer, channel_mode, has_crc)
            if xing_offset is None:
                xing_offsets: tuple[int, ...] = ()
            elif has_crc:
                xing_offsets = (xing_offset, xing_offset - 2)
            else:
                xing_offsets = (xing_offset,)
            is_metadata, gapless = _mp3_metadata(data, position, frame_length, xing_offsets)
            if is_metadata:
                metadata_frames = 1
        elif signature != frame_signature:
            raise AudioParseError("MP3 frame format changes within the stream")
        frame_count += 1
        position += frame_length
    if position != audio_end:
        raise AudioParseError("invalid trailing MP3 data")
    audio_frames = frame_count - metadata_frames
    if audio_frames <= 0:
        raise AudioParseError("MP3 contains no audio frames")
    total_samples = audio_frames * samples_per_frame
    if gapless is not None:
        trimmed = total_samples - gapless[0] - gapless[1]
        if trimmed > 0:
            total_samples = trimmed
    if total_samples <= 0 or sample_rate <= 0:
        raise AudioParseError("MP3 contains no audio duration")
    return Fraction(total_samples, sample_rate)


def _validate_opus_tags(payload: bytes) -> None:
    if len(payload) < 8 or payload[:8] != b"OpusTags":
        raise AudioParseError("missing or invalid OpusTags header")
    if len(payload) < 12:
        raise AudioParseError("truncated OpusTags header")
    vendor_length = int.from_bytes(payload[8:12], "little")
    offset = 12
    if vendor_length > len(payload) - offset:
        raise AudioParseError("truncated OpusTags vendor string")
    offset += vendor_length
    if offset + 4 > len(payload):
        raise AudioParseError("truncated OpusTags comment count")
    comment_count = int.from_bytes(payload[offset : offset + 4], "little")
    offset += 4
    for _ in range(comment_count):
        if offset + 4 > len(payload):
            raise AudioParseError("truncated OpusTags comment")
        length = int.from_bytes(payload[offset : offset + 4], "little")
        offset += 4
        if length > len(payload) - offset:
            raise AudioParseError("truncated OpusTags comment")
        offset += length


def _validate_vorbis_comment(payload: bytes) -> None:
    if len(payload) < 7 or payload[:7] != b"\x03vorbis":
        raise AudioParseError("missing or invalid Vorbis comment header")
    if len(payload) < 11:
        raise AudioParseError("truncated Vorbis comment header")
    vendor_length = int.from_bytes(payload[7:11], "little")
    offset = 11
    if vendor_length > len(payload) - offset:
        raise AudioParseError("truncated Vorbis comment vendor string")
    offset += vendor_length
    if offset + 4 > len(payload):
        raise AudioParseError("truncated Vorbis comment count")
    comment_count = int.from_bytes(payload[offset : offset + 4], "little")
    offset += 4
    for _ in range(comment_count):
        if offset + 4 > len(payload):
            raise AudioParseError("truncated Vorbis comment")
        length = int.from_bytes(payload[offset : offset + 4], "little")
        offset += 4
        if length > len(payload) - offset:
            raise AudioParseError("truncated Vorbis comment")
        offset += length
    if offset >= len(payload) or not payload[offset] & 1:
        raise AudioParseError("missing Vorbis comment framing bit")


def _validate_vorbis_setup(payload: bytes) -> None:
    if len(payload) <= 7 or payload[:7] != b"\x05vorbis":
        raise AudioParseError("missing or invalid Vorbis setup header")


def _ogg_audio_header(payload: bytes) -> tuple[str, int, int]:
    if payload.startswith(b"OpusHead"):
        if len(payload) < 19:
            raise AudioParseError("truncated OpusHead")
        version = payload[8]
        channels = payload[9]
        pre_skip = int.from_bytes(payload[10:12], "little")
        mapping_family = payload[18]
        if version != 1 or channels == 0 or mapping_family > 1:
            raise AudioParseError("invalid OpusHead")
        if mapping_family == 0:
            if len(payload) != 19:
                raise AudioParseError("invalid OpusHead")
        else:
            if len(payload) < 21 + channels:
                raise AudioParseError("truncated OpusHead channel mapping")
            stream_count = payload[19]
            coupled_count = payload[20]
            if stream_count == 0 or coupled_count > stream_count:
                raise AudioParseError("invalid OpusHead channel mapping")
            for mapping in payload[21 : 21 + channels]:
                if mapping != 255 and mapping >= stream_count + coupled_count:
                    raise AudioParseError("invalid OpusHead channel mapping")
        return "opus", 48000, pre_skip
    if payload.startswith(b"\x01vorbis"):
        if len(payload) < 30:
            raise AudioParseError("truncated Vorbis identification header")
        version = int.from_bytes(payload[7:11], "little")
        channels = payload[11]
        sample_rate = int.from_bytes(payload[12:16], "little")
        block_sizes = payload[28]
        block_size_0 = block_sizes & 0x0F
        block_size_1 = block_sizes >> 4
        if (
            version != 0
            or channels == 0
            or sample_rate == 0
            or not 6 <= block_size_0 <= 13
            or not 6 <= block_size_1 <= 13
            or block_size_0 > block_size_1
            or not payload[29] & 1
        ):
            raise AudioParseError("invalid Vorbis identification header")
        return "vorbis", sample_rate, 0
    raise AudioParseError("unsupported Ogg codec")


def parse_ogg(data: bytes) -> Fraction:
    if len(data) < 27 or data[:4] != b"OggS":
        raise AudioParseError("missing Ogg capture pattern")
    position = 0
    serial: int | None = None
    expected_sequence = 0
    codec = ""
    sample_rate = 0
    pre_skip = 0
    headers_seen = 0
    expected_headers = 0
    audio_packets = 0
    last_granule = -1
    saw_eos = False
    packet = bytearray()
    packet_incomplete = False
    first_page = True
    while position < len(data):
        if saw_eos:
            raise AudioParseError("data after Ogg end-of-stream page")
        if position + 27 > len(data) or data[position : position + 4] != b"OggS":
            raise AudioParseError("truncated or invalid Ogg page")
        version = data[position + 4]
        if version != 0:
            raise AudioParseError("unsupported Ogg page version")
        header_type = data[position + 5]
        granule = int.from_bytes(data[position + 6 : position + 14], "little", signed=True)
        page_serial = int.from_bytes(data[position + 14 : position + 18], "little")
        sequence = int.from_bytes(data[position + 18 : position + 22], "little")
        stored_crc = int.from_bytes(data[position + 22 : position + 26], "little")
        segment_count = data[position + 26]
        header_end = position + 27 + segment_count
        if header_end > len(data) or header_type & ~0x07:
            raise AudioParseError("invalid Ogg page header")
        segments = data[position + 27 : header_end]
        page_end = header_end + sum(segments)
        if page_end > len(data):
            raise AudioParseError("truncated Ogg page payload")
        page = bytearray(data[position:page_end])
        page[22:26] = b"\x00\x00\x00\x00"
        if _ogg_crc(page) != stored_crc:
            raise AudioParseError("invalid Ogg page checksum")
        if first_page:
            if not header_type & 0x02 or header_type & 0x01 or sequence != 0:
                raise AudioParseError("invalid initial Ogg page")
            serial = page_serial
        else:
            if header_type & 0x02 or page_serial != serial or sequence != expected_sequence:
                raise AudioParseError("invalid Ogg page sequence")
            if bool(header_type & 0x01) != packet_incomplete:
                raise AudioParseError("invalid Ogg continuation flag")
        packets_on_page = 0
        header_packets_on_page = 0
        audio_packets_on_page = 0
        offset = header_end
        for segment in segments:
            packet.extend(data[offset : offset + segment])
            offset += segment
            if segment == 255:
                continue
            packet_bytes = bytes(packet)
            packet.clear()
            if not packet_bytes:
                raise AudioParseError("empty Ogg packet")
            if not codec:
                codec, sample_rate, pre_skip = _ogg_audio_header(packet_bytes)
                expected_headers = 2 if codec == "opus" else 3
                headers_seen = 1
                header_packets_on_page += 1
            elif headers_seen < expected_headers:
                if codec == "opus":
                    _validate_opus_tags(packet_bytes)
                elif headers_seen == 1:
                    _validate_vorbis_comment(packet_bytes)
                else:
                    _validate_vorbis_setup(packet_bytes)
                headers_seen += 1
                header_packets_on_page += 1
            else:
                audio_packets += 1
                audio_packets_on_page += 1
            packets_on_page += 1
        if segments:
            packet_incomplete = segments[-1] == 255
        if first_page and (packets_on_page != 1 or packet_incomplete or headers_seen != 1):
            raise AudioParseError("invalid initial Ogg page")
        if audio_packets_on_page == 0:
            if header_packets_on_page:
                if granule != 0:
                    raise AudioParseError("invalid Ogg header granule position")
            elif packet_incomplete and granule != -1:
                raise AudioParseError("invalid Ogg header granule position")
        if header_type & 0x04:
            if packet_incomplete:
                raise AudioParseError("incomplete Ogg packet at end of stream")
            saw_eos = True
            last_granule = granule
        expected_sequence = sequence + 1
        first_page = False
        position = page_end
    if not saw_eos:
        raise AudioParseError("Ogg stream has no end-of-stream page")
    if not codec:
        raise AudioParseError("missing Ogg codec header")
    if headers_seen != expected_headers:
        if codec == "opus":
            raise AudioParseError("Opus stream is missing OpusTags")
        raise AudioParseError("Vorbis stream is missing codec headers")
    if audio_packets == 0:
        raise AudioParseError("Ogg stream has no audio packets")
    if last_granule < 0:
        raise AudioParseError("invalid Ogg granule position")
    if codec == "opus":
        samples = last_granule - pre_skip
        if samples <= 0:
            raise AudioParseError("Opus stream has no audio duration")
        return Fraction(samples, 48000)
    if last_granule <= 0:
        raise AudioParseError("Vorbis stream has no audio duration")
    return Fraction(last_granule, sample_rate)


def validate_soundboard_audio(data: bytes, mime: str | None = None) -> Fraction:
    if mime is None:
        if data.startswith(b"OggS"):
            duration = parse_ogg(data)
        else:
            duration = parse_mp3(data)
    elif mime == "audio/mpeg":
        duration = parse_mp3(data)
    elif mime == "audio/ogg":
        duration = parse_ogg(data)
    else:
        raise AudioParseError("unsupported soundboard audio MIME type")
    if duration > MAX_SOUNDBOARD_DURATION:
        raise AudioParseError("sound duration exceeds 5.2 seconds")
    return duration
