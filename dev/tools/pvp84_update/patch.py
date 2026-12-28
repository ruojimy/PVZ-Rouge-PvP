"""Offline release tooling. Wire format = zlib(literal-length, base-offset, copy-length, literals, ...)."""
import hashlib
import io
import struct
import zipfile
import zlib

BLOCK = 1 << 20
MAX_FILE = 1 << 30
TRIPLE = struct.Struct("<III")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _entries(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as apk:
        for info in apk.infolist():
            pos = info.header_offset
            if raw[pos:pos + 4] != b"PK\x03\x04":
                raise ValueError("bad local header")
            name, extra = struct.unpack_from("<HH", raw, pos + 26)
            start = pos + 30 + name + extra
            if start + info.compress_size > len(raw):
                raise ValueError("bad entry length")
            yield info.filename, start, info.compress_size


def apk_spans(old, new):
    # Copy only identical compressed bytes. Alignment, signing blocks and headers stay literal.
    index = {name: (pos, size) for name, pos, size in _entries(old)}
    a, b = memoryview(old), memoryview(new)
    for name, pos, size in sorted(_entries(new), key=lambda x: x[1]):
        off, n = index.get(name, (0, -1))
        if size == n and n >= 32 and a[off:off + n] == b[pos:pos + n]:
            yield pos, off, n


def native_spans(old, new):
    index = {old[i:i + 64]: i for i in range(0, len(old) - 63, 256)}
    start = i = 0
    while i <= len(new) - 64:
        off = index.get(new[i:i + 64])
        if off is None:
            i += 16
            continue
        left = 0
        while i - left > start and off > left and old[off-left-1] == new[i-left-1]:
            left += 1
        n = 64
        end = min(len(old)-off, len(new)-i)
        while n+4096 <= end and old[off+n:off+n+4096] == new[i+n:i+n+4096]:
            n += 4096
        while n < end and old[off+n] == new[i+n]:
            n += 1
        yield i-left, off-left, n+left
        start = i+n
        i = (start+15) & ~15


def encode(old, new, apk=False):
    if not 0 < len(new) <= MAX_FILE or len(old) > MAX_FILE:
        raise ValueError("file outside v1 limits")
    compressor = zlib.compressobj(6)
    out = io.BytesIO()
    at = 0
    def emit(pos, off, n):
        if pos < at:
            raise ValueError("overlapping ranges")
        out.write(compressor.compress(TRIPLE.pack(pos-at, off, n)))
        out.write(compressor.compress(memoryview(new)[at:pos]))
    if old:
        for pos, off, n in (apk_spans if apk else native_spans)(old, new):
            emit(pos, off, n)
            at = pos+n
    if at < len(new):
        emit(len(new), 0, 0)
    out.write(compressor.flush())
    return out.getvalue()


def restore(old, patch, size):
    """Reference decoder for offline checks. The game uses the bounded streaming reader."""
    if not 0 < size <= MAX_FILE:
        raise ValueError("bad target size")
    d = zlib.decompressobj()
    raw = d.decompress(patch, size + 12 * 1000000 + 1)
    if not d.eof or d.unused_data or d.unconsumed_tail:
        raise ValueError("invalid deflate stream")
    pos = count = 0
    out = bytearray()
    while pos < len(raw):
        if len(raw)-pos < 12 or count >= 1000000:
            raise ValueError("bad instruction")
        add, off, n = TRIPLE.unpack_from(raw, pos)
        pos += 12
        count += 1
        if not add+n or pos+add > len(raw) or len(out)+add+n > size or off+n > len(old):
            raise ValueError("bad copy range")
        out.extend(memoryview(raw)[pos:pos+add])
        pos += add
        out.extend(memoryview(old)[off:off+n])
    if len(out) != size:
        raise ValueError("target length")
    return bytes(out)
