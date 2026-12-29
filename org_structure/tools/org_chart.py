"""Draws an organisation chart on one page, as a PDF, PNG or JPG.

The chart is laid out once in points (1/72 inch) and drawn through a small
canvas class per output format, so every format looks the same.
"""
import io
import math

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from odoo.tools.misc import file_path

MM = 72 / 25.4
# Short and long side, in points.
PAGE_SIZES = {
    'a5': (148 * MM, 210 * MM),
    'a4': (210 * MM, 297 * MM),
    'a3': (297 * MM, 420 * MM),
    'a2': (420 * MM, 594 * MM),
    'a1': (594 * MM, 841 * MM),
    'a0': (841 * MM, 1189 * MM),
    'slide': (540, 960),  # PowerPoint widescreen, 13.333 x 7.5 in
}
# Images are 300 dpi, less on the largest sheets to keep memory use sane.
MAX_DPI = 300
MAX_PIXELS = 36_000_000

FONTS = {
    'OrgChart': 'web/static/fonts/google/Open_Sans/Open_Sans-Regular.ttf',
    'OrgChart-Bold': 'web/static/fonts/google/Open_Sans/Open_Sans-Bold.ttf',
}

LEVEL_COLOURS = {
    'company': '#2A3F8F',
    'division': '#5B3DB8',
    'business_unit': '#0A6CF0',
    'location': '#14A3A3',
    'department': '#FF9F1C',
}
TEXT, MUTED, LINE, WHITE = '#26294A', '#5F6388', '#A9ABDC', '#FFFFFF'

# Box and spacing sizes before the chart is scaled to the page.
BOX_WIDTH = 150
BOX_PADDING = 9
STRIPE = 5
NAME_SIZE, NAME_LEADING, NAME_LINES = 10.5, 13, 3
META_SIZE, META_LEADING, META_LINES = 8.5, 11, 2
GAP_X, GAP_Y = 16, 34
LIST_INDENT, LIST_GAP = 20, 10
ROW_GAP = 36
MAX_ROWS = 8


class ChartNode:
    """One box: ``name`` is drawn in bold, ``meta`` lines below it."""

    def __init__(self, level, name='', meta=()):
        self.level = level
        self.name = name
        self.meta = list(meta)
        self.children = []


# ----------------------------------------------------------------------
# Text
# ----------------------------------------------------------------------

def _register_fonts():
    for name, path in FONTS.items():
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, file_path(path)))


def _text_width(text, font, size):
    return pdfmetrics.stringWidth(text, font, size)


def _shorten(text, font, size, width):
    while text and _text_width(text + '…', font, size) > width:
        text = text[:-1]
    return text.rstrip() + '…'


def _wrap(text, font, size, width, max_lines):
    lines, current = [], ''
    for word in text.split():
        candidate = f'{current} {word}'.strip()
        if _text_width(candidate, font, size) <= width:
            current = candidate
            continue
        if current:
            lines.append(current)
        # A single word wider than the box is broken.
        while _text_width(word, font, size) > width:
            cut = len(word) - 1
            while cut > 1 and _text_width(word[:cut], font, size) > width:
                cut -= 1
            lines.append(word[:cut])
            word = word[cut:]
        current = word
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        last = ' '.join(lines[max_lines - 1:])
        lines = lines[:max_lines - 1] + [_shorten(last, font, size, width)]
    return lines


def _box_lines(node):
    """[(text, font, size, leading, colour)] of a box."""
    width = BOX_WIDTH - 2 * BOX_PADDING
    lines = [
        (line, 'OrgChart-Bold', NAME_SIZE, NAME_LEADING, TEXT)
        for line in _wrap(node.name, 'OrgChart-Bold', NAME_SIZE, width, NAME_LINES)
    ]
    for meta in node.meta:
        lines += [
            (line, 'OrgChart', META_SIZE, META_LEADING, MUTED)
            for line in _wrap(meta, 'OrgChart', META_SIZE, width, META_LINES)
        ]
    return lines


# ----------------------------------------------------------------------
# Layout
# ----------------------------------------------------------------------

class _Block:
    """A laid out subtree: its size, where its top box is centred, the boxes
    [(x, y, node)] and the connector segments [(x1, y1, x2, y2)]."""

    def __init__(self):
        self.width = self.height = self.anchor = 0
        self.boxes = []
        self.lines = []

    def add(self, block, dx, dy):
        self.boxes += [(x + dx, y + dy, node) for x, y, node in block.boxes]
        self.lines += [(x1 + dx, y1 + dy, x2 + dx, y2 + dy) for x1, y1, x2, y2 in block.lines]
        self.width = max(self.width, block.width + dx)
        self.height = max(self.height, block.height + dy)


def _layout(node, box_height, tree_depth):
    """Boxes sit side by side under their parent for ``tree_depth`` levels,
    and as an indented list below that."""
    block = _Block()
    if not node.children:
        block.width, block.height, block.anchor = BOX_WIDTH, box_height, BOX_WIDTH / 2
        block.boxes = [(0, 0, node)]
        return block
    children = [_layout(child, box_height, tree_depth - 1) for child in node.children]
    if tree_depth <= 0:
        block.width, block.height, block.anchor = BOX_WIDTH, box_height, BOX_WIDTH / 2
        block.boxes = [(0, 0, node)]
        y = box_height + LIST_GAP
        rail = LIST_INDENT / 2
        for child in children:
            block.add(child, LIST_INDENT, y)
            middle = y + box_height / 2
            block.lines.append((rail, middle, LIST_INDENT, middle))
            y = block.height + LIST_GAP
        block.lines.append((rail, box_height, rail, middle))
        return block
    x, anchors = 0, []
    top = box_height + GAP_Y
    for child in children:
        block.add(child, x, top)
        anchors.append(x + child.anchor)
        x += child.width + GAP_X
    # Children start at x=0 and are at least as wide as a box, so the
    # centred parent never sticks out.
    block.anchor = (anchors[0] + anchors[-1]) / 2
    block.boxes.append((block.anchor - BOX_WIDTH / 2, 0, node))
    middle = box_height + GAP_Y / 2
    block.lines.append((block.anchor, box_height, block.anchor, middle))
    if len(anchors) > 1:
        block.lines.append((anchors[0], middle, anchors[-1], middle))
    block.lines += [(anchor, middle, anchor, top) for anchor in anchors]
    return block


def _arrange(blocks, max_width):
    """Put the top-level subtrees in rows no wider than ``max_width``."""
    rows, x = [[]], 0
    for block in blocks:
        if rows[-1] and x + block.width > max_width:
            rows.append([])
            x = 0
        rows[-1].append(block)
        x += block.width + 2 * GAP_X
    chart, y = _Block(), 0
    width = max(sum(block.width for block in row) + 2 * GAP_X * (len(row) - 1) for row in rows)
    for row in rows:
        x = (width - sum(block.width for block in row) - 2 * GAP_X * (len(row) - 1)) / 2
        for block in row:
            chart.add(block, x, y)
            x += block.width + 2 * GAP_X
        y = chart.height + ROW_GAP
    return chart


def _depth(node):
    return 1 + max((_depth(child) for child in node.children), default=0)


def _best_layout(roots, box_height, areas, max_scale):
    """Try each combination of tree depth, rows and page orientation, and
    keep the one whose boxes come out largest."""
    best = None
    for tree_depth in range(max(map(_depth, roots)) - 1, -1, -1):
        blocks = [_layout(root, box_height, tree_depth) for root in roots]
        total = sum(block.width for block in blocks) + 2 * GAP_X * (len(blocks) - 1)
        widest = max(block.width for block in blocks)
        for rows in range(1, min(len(blocks), MAX_ROWS) + 1):
            chart = _arrange(blocks, max(widest, total / rows) + 0.01)
            for index, (width, height) in enumerate(areas):
                scale = min(width / chart.width, height / chart.height, max_scale)
                # Earlier candidates look more like a classic chart: only
                # give them up for a clear gain in size.
                if best is None or scale > best[0] * 1.05:
                    best = (scale, chart, index)
    return best


# ----------------------------------------------------------------------
# Output formats
# ----------------------------------------------------------------------

class _PdfCanvas:
    min_line = 0

    def __init__(self, width, height, title):
        self.height = height
        self.buffer = io.BytesIO()
        self.canvas = Canvas(self.buffer, pagesize=(width, height))
        self.canvas.setTitle(title)

    def line(self, x1, y1, x2, y2, colour, width):
        self.canvas.setStrokeColor(HexColor(colour))
        self.canvas.setLineWidth(width)
        self.canvas.setLineCap(2)
        self.canvas.line(x1, self.height - y1, x2, self.height - y2)

    def box(self, x, y, width, height, radius, fill):
        self.canvas.setFillColor(HexColor(fill))
        self.canvas.roundRect(x, self.height - y - height, width, height, radius,
                              stroke=0, fill=1)

    def text(self, x, y, text, font, size, colour, centred=False):
        self.canvas.setFillColor(HexColor(colour))
        self.canvas.setFont(font, size)
        draw = self.canvas.drawCentredString if centred else self.canvas.drawString
        draw(x, self.height - y, text)

    def output(self):
        self.canvas.showPage()
        self.canvas.save()
        return self.buffer.getvalue()


class _ImageCanvas:
    def __init__(self, width, height, file_format):
        self.file_format = file_format
        self.dpi = min(MAX_DPI, int(72 * math.sqrt(MAX_PIXELS / (width * height))))
        self.ratio = self.dpi / 72
        self.min_line = 1.5 / self.ratio  # never lost to pixel rounding
        self.image = Image.new('RGB', (round(width * self.ratio), round(height * self.ratio)), WHITE)
        self.draw = ImageDraw.Draw(self.image)
        self.fonts = {}

    def _px(self, *values):
        return [round(value * self.ratio) for value in values]

    def line(self, x1, y1, x2, y2, colour, width):
        self.draw.line(self._px(x1, y1, x2, y2), fill=colour, width=max(1, *self._px(width)))

    def box(self, x, y, width, height, radius, fill):
        self.draw.rounded_rectangle(
            self._px(x, y, x + width, y + height), radius=radius * self.ratio, fill=fill)

    def text(self, x, y, text, font, size, colour, centred=False):
        key = (font, size)
        if key not in self.fonts:
            self.fonts[key] = ImageFont.truetype(file_path(FONTS[font]), max(1, size * self.ratio))
        self.draw.text((x * self.ratio, y * self.ratio), text, fill=colour,
                       font=self.fonts[key], anchor='ms' if centred else 'ls')

    def output(self):
        buffer = io.BytesIO()
        dpi = (self.dpi, self.dpi)
        if self.file_format == 'jpg':
            self.image.save(buffer, 'JPEG', quality=92, subsampling=0, dpi=dpi)
        else:
            self.image.save(buffer, 'PNG', dpi=dpi)
        return buffer.getvalue()


def render_org_chart(roots, page_size, file_format, title, subtitle, level_labels):
    """The chart of the ``roots`` (ChartNodes) as bytes.

    ``level_labels``: {level: label}, in the order of the legend.
    Paper is turned whichever way fits the chart best; slides are landscape.
    """
    _register_fonts()
    short, long = PAGE_SIZES[page_size]
    pages = [(long, short)] if page_size == 'slide' else [(long, short), (short, long)]
    margin = short * 0.045
    title_size, small_size = short * 0.032, short * 0.017
    header, footer = title_size * 2, small_size * 2.6
    areas = [(width - 2 * margin, height - 2 * margin - header - footer) for width, height in pages]

    nodes, stack = [], list(roots)
    while stack:
        node = stack.pop()
        nodes.append(node)
        stack += node.children
    texts = {node: _box_lines(node) for node in nodes}
    box_height = STRIPE + 2 * BOX_PADDING + max(
        max(sum(line[3] for line in lines) for lines in texts.values()), NAME_LEADING)

    scale, chart, index = _best_layout(roots, box_height, areas, max_scale=short / 400)
    width, height = pages[index]
    area_width, area_height = areas[index]
    left = margin + (area_width - chart.width * scale) / 2
    top = margin + header + (area_height - chart.height * scale) / 2

    canvas = (_PdfCanvas(width, height, title) if file_format == 'pdf'
              else _ImageCanvas(width, height, file_format))
    canvas.text(margin, margin + title_size, title, 'OrgChart-Bold', title_size, TEXT)
    subtitle_width = _text_width(subtitle, 'OrgChart', small_size)
    canvas.text(width - margin - subtitle_width, margin + title_size, subtitle,
                'OrgChart', small_size, MUTED)

    for x1, y1, x2, y2 in chart.lines:
        canvas.line(left + x1 * scale, top + y1 * scale, left + x2 * scale, top + y2 * scale,
                    LINE, 1.2 * scale)
    for x, y, node in chart.boxes:
        x, y = left + x * scale, top + y * scale
        colour = LEVEL_COLOURS[node.level]
        box_width, full_height, radius = BOX_WIDTH * scale, box_height * scale, 6 * scale
        border = max(1.2 * scale, canvas.min_line)
        # A coloured box with a white one over it leaves the stripe on top.
        canvas.box(x, y, box_width, full_height, radius, colour)
        canvas.box(x + border, y + STRIPE * scale, box_width - 2 * border,
                   full_height - STRIPE * scale - border, radius * 0.8, WHITE)
        lines = texts[node]
        text_y = y + (STRIPE + (box_height - STRIPE - sum(line[3] for line in lines)) / 2) * scale
        for text, font, size, leading, text_colour in lines:
            canvas.text(x + box_width / 2, text_y + (leading + size * 0.7) / 2 * scale, text,
                        font, size * scale, text_colour, centred=True)
            text_y += leading * scale

    levels = {node.level for node in nodes}
    x, baseline = margin, height - margin
    for level, label in level_labels.items():
        if level not in levels:
            continue
        canvas.box(x, baseline - small_size * 0.8, small_size, small_size, small_size * 0.25,
                   LEVEL_COLOURS[level])
        canvas.text(x + small_size * 1.5, baseline, label, 'OrgChart', small_size, MUTED)
        x += small_size * 3.5 + _text_width(label, 'OrgChart', small_size)
    return canvas.output()
