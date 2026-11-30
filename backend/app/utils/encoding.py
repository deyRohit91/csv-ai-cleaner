import codecs
import csv
from pathlib import Path

from charset_normalizer import from_bytes

SAMPLE_WINDOW = 64 * 1024
MAX_ENCODING_SAMPLE = 512 * 1024


def _is_utf8(raw: bytes) -> bool:
    try:
        codecs.getincrementaldecoder("utf-8")().decode(raw, final=False)
        return True
    except UnicodeDecodeError:
        return False


def _unicode_byte_order_mark(raw: bytes) -> str | None:
    if raw.startswith(codecs.BOM_UTF32_LE):
        return "utf-32"
    if raw.startswith(codecs.BOM_UTF32_BE):
        return "utf-32"
    if raw.startswith(codecs.BOM_UTF8):
        return "utf-8-sig"
    if raw.startswith(codecs.BOM_UTF16_LE):
        return "utf-16"
    if raw.startswith(codecs.BOM_UTF16_BE):
        return "utf-16"
    return None


def _detect_bomless_unicode(raw: bytes) -> str | None:
    if len(raw) < 8:
        return None

    octets = [raw[index::4] for index in range(4)]
    ratios = [part.count(0) / len(part) for part in octets]
    if ratios[0] < 0.1 and all(ratio > 0.7 for ratio in ratios[1:]):
        return "utf-32-le"
    if ratios[3] < 0.1 and all(ratio > 0.7 for ratio in ratios[:3]):
        return "utf-32-be"

    even = raw[0::2]
    odd = raw[1::2]
    even_zeros = even.count(0) / len(even)
    odd_zeros = odd.count(0) / len(odd)
    if odd_zeros > 0.3 and even_zeros < 0.1:
        return "utf-16-le"
    if even_zeros > 0.3 and odd_zeros < 0.1:
        return "utf-16-be"
    return None


def detect_encoding(raw: bytes) -> str:
    bom_encoding = _unicode_byte_order_mark(raw)
    if bom_encoding:
        return bom_encoding
    unicode_encoding = _detect_bomless_unicode(raw)
    if unicode_encoding:
        return unicode_encoding
    if _is_utf8(raw):
        return "utf-8"
    best = from_bytes(raw).best()
    return best.encoding if best else "cp1252"


def _sample_file(path: Path, size: int, error_offset: int) -> bytes:
    window = min(SAMPLE_WINDOW, size)
    positions = {
        0,
        max(0, error_offset - window // 2),
        max(0, size - window),
    }
    for fraction in (0.25, 0.5, 0.75):
        positions.add(max(0, min(size - window, int(size * fraction) - window // 2)))

    samples: list[bytes] = []
    with path.open("rb") as file:
        for position in sorted(positions):
            file.seek(position)
            sample = file.read(window)
            if position == 0 and sample.startswith(codecs.BOM_UTF8):
                sample = sample[len(codecs.BOM_UTF8):]
            samples.append(sample)
    return b"\n".join(samples)[:MAX_ENCODING_SAMPLE]


def detect_encoding_file(path: Path) -> str:
    path = Path(path)
    with path.open("rb") as file:
        prefix = file.read(SAMPLE_WINDOW)
        detected = detect_encoding(prefix)
        if detected not in {"utf-8", "utf-8-sig"}:
            return detected

        decoder = codecs.getincrementaldecoder(detected)()
        file.seek(0)
        offset = 0
        while chunk := file.read(SAMPLE_WINDOW):
            try:
                decoder.decode(chunk)
            except UnicodeDecodeError as exc:
                error_offset = offset + exc.start
                sample = _sample_file(path, path.stat().st_size, error_offset)
                best = from_bytes(sample).best()
                return best.encoding if best else "cp1252"
            offset += len(chunk)
        try:
            decoder.decode(b"", final=True)
        except UnicodeDecodeError as exc:
            sample = _sample_file(path, path.stat().st_size, offset + exc.start)
            best = from_bytes(sample).best()
            return best.encoding if best else "cp1252"
    return detected


def detect_delimiter(text: str) -> str:
    lines = [line for line in text.splitlines() if line.strip()][:20]
    best, best_score = ",", 0.0
    for delimiter in (",", ";", "\t", "|"):
        try:
            counts = [len(row) for row in csv.reader(lines, delimiter=delimiter)]
        except csv.Error:
            continue
        if not counts or max(counts) < 2:
            continue
        modal = max(set(counts), key=counts.count)
        score = (counts.count(modal) / len(counts)) * modal
        if score > best_score:
            best, best_score = delimiter, score
    return best