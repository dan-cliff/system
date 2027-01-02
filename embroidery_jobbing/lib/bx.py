"""Read Embrilliance .bx keyboard fonts made from stitch files.

A .bx file installs a font in Embrilliance. The fonts font shops sell as
"BX fonts" are made from one stitch file per letter (``Upper A.pes``,
``Lower A.pes``, ``Number 0.pes``, ...); this module reads the stitches of
each letter back out so Odoo can type names with them.

Layout, as far as it is needed here (all numbers little endian):

* ``BX001`` then ``IDMDTL`` records: ``uint32`` item count, then items of
  ``uint32`` tag, NUL-terminated key, ``uint32`` length and the value.
* The font itself follows ``BRITONLEAPDIG003``, a NUL and the ``uint32``
  size of the unpacked font: a bzip2 stream without its ``BZh`` header.
* In the unpacked font each letter starts with ``uint32 2, uint32 2,
  uint32 n``, then ``n`` colour numbers (``uint32``), ``n`` stitch flags
  (4 bytes, the first is 2 where a move starts), ``n`` X moves and ``n``
  Y moves (``int16``, 1/40 mm, Y up). IDMDTL records after it hold the
  stitch file it came from and, in the record naming that file, the
  letter's box on the font's baseline (six floats, 0.1 mm, Y up).

Embrilliance's own outline fonts (.bf inside product installers such as
PatchArtist) are drawn at run time and have no stitches: they are refused.
"""

import bz2
import re
import struct
from array import array

from . import pes

BX_MAGIC = b'BX001'
FONT_MAGIC = b'BRITONLEAPDIG003'
RECORD = b'IDMDTL'
GLYPH_HEADER = b'\x02\x00\x00\x00\x02\x00\x00\x00'
UNITS_PER_MM_TENTH = 4          # stitches are in 1/40 mm, Odoo works in 0.1 mm
MAX_FONT_SIZE = 64 * 1024 * 1024
MAX_GLYPH_STITCHES = 200000
LONG_STITCH = 70                # 7 mm: a longer lone "stitch" inside a letter is a move

SYMBOL_NAMES = {
    'and': '&', 'ampersand': '&', 'at': '@', 'dollar': '$', 'exclamation': '!',
    'exclaim': '!', 'period': '.', 'fullstop': '.', 'full stop': '.', 'dot': '.',
    'question': '?', 'comma': ',', 'apostrophe': "'", 'hyphen': '-', 'dash': '-',
    'minus': '-', 'plus': '+', 'hash': '#', 'pound': '#', 'number sign': '#',
    'colon': ':', 'semicolon': ';', 'quote': '"', 'quotes': '"', 'slash': '/',
    'percent': '%', 'asterisk': '*', 'star': '*', 'equals': '=', 'underscore': '_',
    'open paren': '(', 'left paren': '(', 'close paren': ')', 'right paren': ')',
    'tilde': '~',
}


class BxError(ValueError):
    """The file is not a stitch-based BX font this module can read."""


class Glyph:
    """One letter: its stitches in 0.1 mm from the bottom left corner of its
    box, Y down as in .pes files (so the letter is at negative Y). ``descent``
    is how far the letter drops below the baseline."""

    def __init__(self):
        self.character = ''
        self.key = ''
        self.source = ''
        self.commands = []   # (x, y, kind) with kind pes.STITCH or pes.JUMP
        self.width = 0.0     # 0.1 mm
        self.height = 0.0    # 0.1 mm
        self.descent = 0.0   # below the baseline (positive), 0.1 mm

    @property
    def stitch_count(self):
        return sum(1 for c in self.commands if c[2] == pes.STITCH)


class Font:
    def __init__(self):
        self.name = ''
        self.notes = ''
        self.glyphs = []


def _records(data, start=0, end=None):
    """Yield (offset, {key: value}) for each IDMDTL record in data[start:end]."""
    end = len(data) if end is None else end
    at = data.find(RECORD, start, end)
    while at >= 0:
        items, pos = [], at + 10
        try:
            count = struct.unpack_from('<I', data, at + 6)[0]
            if count > 1000:
                raise ValueError
            for _i in range(count):
                pos += 4
                nul = data.index(b'\x00', pos, min(pos + 256, end))
                key = data[pos:nul]
                size = struct.unpack_from('<I', data, nul + 1)[0]
                pos = nul + 5
                if pos + size > end:
                    raise ValueError
                items.append((key, data[pos:pos + size]))
                pos += size
        except (ValueError, struct.error):
            items = []
            pos = at + 6
        if items:
            yield at, items
        at = data.find(RECORD, max(pos, at + 6), end)


def _text(value):
    return value.split(b'\x00', 1)[0].decode('utf-8', 'replace').strip()


def _unpack_font(data):
    """The unpacked font blocks of a .bx file (there can be several)."""
    blocks = []
    at = data.find(FONT_MAGIC)
    while at >= 0:
        body = at + len(FONT_MAGIC) + 1
        size = struct.unpack_from('<I', data, body)[0] if body + 4 <= len(data) else 0
        stream = data[body + 4:]
        if stream.startswith(b'1AY&SY'):
            stream = b'BZh9' + stream
        if stream.startswith(b'BZh') and 0 < size <= MAX_FONT_SIZE:
            try:
                unpacked = bz2.BZ2Decompressor().decompress(stream, max_length=size)
            except (OSError, ValueError, EOFError):
                unpacked = b''
            if unpacked:
                blocks.append(unpacked)
        at = data.find(FONT_MAGIC, at + 1)
    return blocks


def _glyph_blobs(data):
    """(start, stitch count, end) of each letter's stitch arrays."""
    blobs = []
    at = data.find(GLYPH_HEADER)
    while at >= 0:
        count = struct.unpack_from('<I', data, at + 8)[0] if at + 12 <= len(data) else 0
        end = at + 12 + 12 * count
        if 0 < count <= MAX_GLYPH_STITCHES and end <= len(data):
            colours = array('I', data[at + 12:at + 12 + 4 * count])
            flags = data[at + 12 + 4 * count:at + 12 + 8 * count]
            if max(colours) < 64 and max(flags) < 16:
                blobs.append((at, count, end))
                at = data.find(GLYPH_HEADER, end)
                continue
        at = data.find(GLYPH_HEADER, at + 1)
    return blobs


def character_from_name(name, key=''):
    """The character a letter's stitch file stands for, as Embrilliance maps
    it when it builds a BX font (``Upper A 3 Inch.pes`` is ``A``)."""
    stem = re.sub(r'\.[A-Za-z0-9]{2,4}$', '', name or '').strip()
    low = stem.lower().replace('_', ' ').replace('-', ' ')
    match = re.search(r'\b(upper|uppercase|cap|caps|capital|uc)\s*([a-z])\b', low)
    if match:
        return match.group(2).upper()
    match = re.search(r'\b(lower|lowercase|small|lc)\s*([a-z])\b', low)
    if match:
        return match.group(2)
    match = re.search(r'\b(number|num|digit|numeral)\s*([0-9])\b', low)
    if match:
        return match.group(2)
    words = re.sub(r'\b(bonus|symbol|punctuation|punct|mark|sign)\b', ' ', low)
    for word, symbol in sorted(SYMBOL_NAMES.items(), key=lambda item: -len(item[0])):
        if re.search(r'\b%s\b' % re.escape(word), words):
            return symbol
    match = re.match(r'^\s*([A-Za-z0-9])(\s|$)', stem)
    if match:
        return match.group(1)
    return key[:1]


def _glyph(data, start, count, meta_end):
    glyph = Glyph()
    base = start + 12
    flags = data[base + 4 * count:base + 8 * count]
    xs = array('h', data[base + 8 * count:base + 10 * count])
    ys = array('h', data[base + 10 * count:base + 12 * count])
    points, x, y = [], 0, 0
    for i in range(count):
        x += xs[i]
        y += ys[i]
        points.append((x, y, bool(flags[4 * i] & 2)))
    min_x = min(p[0] for p in points) / UNITS_PER_MM_TENTH
    max_x = max(p[0] for p in points) / UNITS_PER_MM_TENTH
    min_y = min(p[1] for p in points) / UNITS_PER_MM_TENTH
    max_y = max(p[1] for p in points) / UNITS_PER_MM_TENTH
    # The letter's box on the baseline, from the record naming its stitch file.
    box = None
    for _at, items in _records(data, base + 12 * count, meta_end):
        values = dict(items)
        if not any(b'\t\t\t' in value for value in values.values()):
            continue
        for key, value in items:
            if b'\t\t\t' in value and not glyph.source:
                glyph.source = _text(value.rsplit(b'\t\t\t', 1)[-1].split(b'\t', 1)[0])
            elif len(value) == 2 and value[1:] == b'\x00' and 32 < value[0] < 127 and not glyph.key:
                glyph.key = chr(value[0])
            elif len(value) == 24:
                box = struct.unpack('<6f', value)
    height = max_y - min_y
    if box and abs((box[3] - box[0]) - (max_x - min_x)) < 20 and abs((box[4] - box[1]) - height) < 20:
        descent = max(-box[1], 0.0)
    else:
        descent = 0.0
    glyph.width = max_x - min_x
    glyph.height = height
    glyph.descent = min(descent, height)
    placed = [(round(px / UNITS_PER_MM_TENTH - min_x, 1), round(min_y - py / UNITS_PER_MM_TENTH, 1), move)
              for px, py, move in points]
    lengths = [0.0] + [((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 for a, b in zip(placed, placed[1:])] + [0.0]
    for i, (gx, gy, move) in enumerate(placed):
        kind = pes.STITCH
        if i == 0 or move:
            kind = pes.JUMP
        elif lengths[i] > LONG_STITCH and max(lengths[i - 1], lengths[i + 1]) < lengths[i] / 2:
            # A long stitch between short ones travels to another part of
            # the letter (the dot of an i); the sides of a wide satin column
            # are all long.
            kind = pes.JUMP
        glyph.commands.append((gx, gy, kind))
    glyph.character = character_from_name(glyph.source, glyph.key)
    return glyph


def read_bx(data):
    """The Font in a .bx file's bytes. Raises BxError if it holds no letters
    made of stitches."""
    if not data.startswith(BX_MAGIC):
        raise BxError('This is not an Embrilliance .bx file.')
    font = Font()
    for _at, items in _records(data, 0, data.find(FONT_MAGIC) if FONT_MAGIC in data else None):
        values = dict(items)
        if b'installName' in values and not font.name:
            font.name = _text(values[b'installName'])
    for block in _unpack_font(data):
        blobs = _glyph_blobs(block)
        if not blobs:
            continue
        for number, (start, count, end) in enumerate(blobs):
            meta_end = blobs[number + 1][0] if number + 1 < len(blobs) else len(block)
            glyph = _glyph(block, start, count, meta_end)
            if glyph.stitch_count >= 10:
                font.glyphs.append(glyph)
        for match in re.finditer(rb'usage\x00.{4}([\x20-\x7e]{10,400})\x00', block, re.S):
            font.notes = match.group(1).decode('ascii', 'replace')
            break
        copyright_match = re.search(rb'(Copyright[\x20-\x7e]{3,200})\x00', block)
        if copyright_match:
            font.notes = ('%s\n%s' % (copyright_match.group(1).decode('ascii', 'replace'), font.notes)).strip()
        break
    if not font.glyphs:
        raise BxError('No stitched letters were found in this .bx file. Only fonts made from '
                      'stitch files (the BX fonts sold by embroidery font shops) can be used; '
                      'Embrilliance\'s own outline fonts cannot.')
    return font
