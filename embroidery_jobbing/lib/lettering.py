"""Type text with the stitched letters of a font and put it on a design.

All coordinates are in 0.1 mm with Y down, as in .pes files. A letter's
stitches (see ``bx.Glyph``) start at the bottom left corner of its box, so
the letter itself is at negative Y, and it drops ``descent`` below the
baseline.
"""

import math

from PIL import Image, ImageDraw, ImageFilter

from . import digitise, pes

ALIGN_LEFT = 'left'
ALIGN_CENTRE = 'centre'
ALIGN_RIGHT = 'right'
SHORT_MOVE = 10          # 1 mm: stitch across rather than jump
FILL_MM_PER_PX = 0.2


class LetteringError(ValueError):
    """The text cannot be stitched with the font."""


class Letter:
    """A font's letter as the layout needs it (built from a bx.Glyph or from
    what Odoo stores of one)."""

    def __init__(self, commands, width, height, descent):
        self.commands = commands
        self.width = width
        self.height = height
        self.descent = descent


class Style:
    """How a text is set. Sizes in mm; ``x_mm`` / ``y_mm`` place the text's
    anchor from the middle of the design (Y up), ``rotation`` is in degrees
    anticlockwise. ``fill_margin_mm`` > 0 stitches a fill that far around the
    letters, behind them."""

    def __init__(self, height_mm=0.0, letter_spacing_mm=1.0, space_mm=0.0, align=ALIGN_CENTRE,
                 x_mm=0.0, y_mm=0.0, rotation=0.0, max_width_mm=0.0, fill_margin_mm=0.0,
                 fill_angle=45.0, fill_row_spacing_mm=0.4, fill_stitch_length_mm=3.5):
        self.height_mm = height_mm
        self.letter_spacing_mm = letter_spacing_mm
        self.space_mm = space_mm
        self.align = align
        self.x_mm = x_mm
        self.y_mm = y_mm
        self.rotation = rotation
        self.max_width_mm = max_width_mm
        self.fill_margin_mm = fill_margin_mm
        self.fill_angle = fill_angle
        self.fill_row_spacing_mm = fill_row_spacing_mm
        self.fill_stitch_length_mm = fill_stitch_length_mm


class SetText:
    """A text set in a font: its commands, and the fill behind it (if any)."""

    def __init__(self):
        self.commands = []
        self.fill = []
        self.scale = 1.0
        self.width_mm = 0.0
        self.height_mm = 0.0


def missing_characters(letters, text):
    return sorted({c for c in text if not c.isspace() and c not in letters})


def set_text(letters, reference_height, text, style, origin=(0.0, 0.0)):
    """Set ``text`` with ``letters`` ({character: Letter}).

    ``reference_height`` (0.1 mm) is the height the font's size is measured
    by (its capitals), so ``style.height_mm`` sizes capitals; ``origin`` is
    the middle of the design the text goes on.
    """
    text = (text or '').strip()
    result = SetText()
    if not text:
        return result
    missing = missing_characters(letters, text)
    if missing:
        raise LetteringError('The font has no %s.' % ', '.join('"%s"' % c for c in missing))
    reference_height = reference_height or max(letter.height for letter in letters.values())
    spacing = style.letter_spacing_mm * 10
    space = style.space_mm * 10 if style.space_mm > 0 else reference_height * 0.35
    placed = []
    pen = 0.0
    for character in text:
        if character.isspace():
            pen += space
            continue
        letter = letters[character]
        placed.append((pen, letter))
        pen += letter.width + spacing
    width = max(pen - spacing, 1.0)
    scale = (style.height_mm * 10 / reference_height) if style.height_mm > 0 else 1.0
    if style.max_width_mm > 0 and width * scale > style.max_width_mm * 10:
        scale = style.max_width_mm * 10 / width
    if style.align == ALIGN_LEFT:
        shift_x = 0.0
    elif style.align == ALIGN_RIGHT:
        shift_x = -width
    else:
        shift_x = -width / 2
    # The anchor sits in the middle of the capitals' height.
    shift_y = reference_height / 2
    theta = math.radians(style.rotation or 0.0)
    cos, sin = math.cos(theta), math.sin(theta)
    anchor_x = origin[0] + style.x_mm * 10
    anchor_y = origin[1] - style.y_mm * 10

    def place(x, y):
        x, y = (x + shift_x) * scale, (y + shift_y) * scale
        return anchor_x + x * cos + y * sin, anchor_y - x * sin + y * cos

    commands = []
    for pen_x, letter in placed:
        for gx, gy, kind in letter.commands:
            x, y = place(pen_x + gx, gy + letter.descent)
            if kind != pes.STITCH and commands and math.hypot(x - commands[-1][0], y - commands[-1][1]) < SHORT_MOVE:
                kind = pes.STITCH
            commands.append((x, y, kind))
    result.commands = commands
    result.scale = scale
    result.width_mm = width * scale / 10
    result.height_mm = reference_height * scale / 10
    if style.fill_margin_mm > 0:
        result.fill = fill_behind(commands, style)
    return result


def fill_behind(commands, style):
    """A tatami fill covering the letters and ``style.fill_margin_mm`` around
    them, with the counters (the inside of an "o") filled in."""
    stitched = [c for c in commands if c[2] == pes.STITCH]
    if not stitched:
        return []
    margin = style.fill_margin_mm * 10
    left = min(c[0] for c in stitched) - margin - 20
    top = min(c[1] for c in stitched) - margin - 20
    right = max(c[0] for c in stitched) + margin + 20
    bottom = max(c[1] for c in stitched) + margin + 20
    units_per_px = FILL_MM_PER_PX * 10
    size = (int((right - left) / units_per_px) + 1, int((bottom - top) / units_per_px) + 1)
    if size[0] * size[1] > 16_000_000:
        raise LetteringError('The text is too big to fill behind.')
    mask = Image.new('L', size, 0)
    draw = ImageDraw.Draw(mask)
    previous = None
    line_width = max(1, round(0.8 / FILL_MM_PER_PX))
    for x, y, kind in commands:
        point = ((x - left) / units_per_px, (y - top) / units_per_px)
        if kind == pes.STITCH and previous is not None:
            draw.line([previous, point], fill=255, width=line_width)
        previous = point
    margin_px = margin / units_per_px
    if margin_px >= 1:
        # Grow by the margin with rounded corners: blur, then keep what the
        # letters reach (a blurred edge falls to ~2% two sigmas out).
        mask = mask.filter(ImageFilter.GaussianBlur(margin_px / 2)).point(lambda v: 255 if v >= 6 else 0)
    # Fill the counters: everything the outside can't reach is inside.
    outside = mask.copy()
    ImageDraw.floodfill(outside, (0, 0), 128)
    mask = outside.point(lambda v: 0 if v == 128 else 255)
    spacing_px = style.fill_row_spacing_mm / FILL_MM_PER_PX
    stitch_px = style.fill_stitch_length_mm / FILL_MM_PER_PX
    runs = []
    under = mask.filter(ImageFilter.MinFilter(max(1, round(0.6 / FILL_MM_PER_PX)) * 2 + 1))
    if under.getbbox():
        runs += digitise._order_runs(
            digitise.fill_runs(under, style.fill_angle + 90, 2.0 / FILL_MM_PER_PX, 3.0 / FILL_MM_PER_PX,
                               stagger=False, min_run_px=2, max_link_px=2.5 / FILL_MM_PER_PX), (0, 0))
    top_runs = digitise.fill_runs(mask, style.fill_angle, spacing_px, stitch_px, stagger=True,
                                  min_run_px=2, max_link_px=2.0 / FILL_MM_PER_PX)
    runs += digitise._order_runs(top_runs, runs[-1][-1] if runs else (0, 0))
    runs = [[(left + x * units_per_px, top + y * units_per_px) for x, y in run] for run in runs]
    if not runs:
        return []
    return digitise.stitch_runs(runs, runs[0][0], longest=round(style.fill_stitch_length_mm * 10) + 1)


def split_blocks(design):
    """A read .pes design (pes.Design) as (blocks, threads) for pes.write_pes."""
    blocks = [[]]
    for command in design.commands:
        if command[2] == pes.COLOR:
            blocks.append([])
        else:
            blocks[-1].append(command)
    threads = [{key: color.get(key) for key in ('name', 'hex', 'catalog', 'brand')}
               for color in design.colors]
    while len(threads) < len(blocks):
        threads.append(dict(threads[-1]) if threads else {'name': 'Black', 'hex': '#000000'})
    return blocks, threads[:len(blocks)]


def centre(blocks):
    points = [(c[0], c[1]) for block in blocks for c in block if c[2] == pes.STITCH]
    if not points:
        return 0.0, 0.0
    return ((min(p[0] for p in points) + max(p[0] for p in points)) / 2,
            (min(p[1] for p in points) + max(p[1] for p in points)) / 2)


def _thread_key(thread):
    return ((thread.get('hex') or '').lower(), thread.get('name') or '', thread.get('catalog') or '')


def merge(parts):
    """Join (commands, thread) parts in order into blocks and threads, running
    parts in the same thread one after the other without a colour change."""
    blocks, threads = [], []
    for commands, thread in parts:
        if not any(c[2] == pes.STITCH for c in commands):
            continue
        commands = list(commands)
        if blocks and _thread_key(threads[-1]) == _thread_key(thread):
            first = commands[0]
            if first[2] == pes.STITCH:
                commands[0] = (first[0], first[1], pes.JUMP)
            blocks[-1].extend(commands)
        else:
            blocks.append(commands)
            threads.append(thread)
    return blocks, threads
