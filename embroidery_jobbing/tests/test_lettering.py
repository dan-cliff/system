# -*- coding: utf-8 -*-
import base64
import bz2
import struct

from odoo.exceptions import UserError
from odoo.tests import BaseCase, TransactionCase, tagged

from ..lib import bx, lettering, pes
from .common import SAMPLE_BLOCKS, make_pes


def _item(key, value):
    return struct.pack('<I', 5) + key + b'\x00' + struct.pack('<I', len(value)) + value


def _record(*items):
    return b'IDMDTL' + struct.pack('<I', len(items)) + b''.join(items)


def _zigzag(width, height):
    """Satin-like columns at most 6 mm wide filling a width x height box
    (0.1 mm): absolute points in 1/40 mm centred on the box, and the index
    where each column starts."""
    points, starts = [], []
    w, h = width * 4, height * 4
    columns = max(1, -(-int(width) // 60))
    column_width = w / columns
    for column in range(columns):
        starts.append(len(points))
        x0 = -w / 2 + column * column_width
        y = -h / 2
        step = 0
        while y <= h / 2:
            points.append((round(x0 if step % 2 else x0 + column_width), round(y)))
            y += 8
            step += 1
    return points, starts


def make_bx(letters, name='Test Font'):
    """A .bx font in Embrilliance's layout. ``letters`` holds (stitch file
    name, key, width, height, descent) per letter (0.1 mm)."""
    payload = struct.pack('<I', len(letters))
    for source, key, width, height, descent in letters:
        points, starts = _zigzag(width, height)
        count = len(points)
        flags = b''.join(struct.pack('<I', 2 if i in starts else 0x10000) for i in range(count))
        xs, ys, px, py = [], [], 0, 0
        for x, y in points:
            xs.append(x - px)
            ys.append(y - py)
            px, py = x, y
        payload += b'\x02\x00\x00\x00\x02\x00\x00\x00' + struct.pack('<I', count)
        payload += b'\x00' * (4 * count) + flags
        payload += struct.pack('<%dh' % count, *xs) + struct.pack('<%dh' % count, *ys)
        payload += _record(_item(b'>', b'original\x00'))
        payload += _record(
            _item(b'9', ('C:\\Fonts\\Test\\\t\t\t%s\t' % source).encode() + b'\x00'),
            _item(b'X', key.encode() + b'\x00'),
            _item(b'\x0c', struct.pack('<6f', 1000.0, -descent, 0.0, 1000.0 + width, height - descent, 0.0)),
        )
        payload += b'\x00' * 8
    packed = bz2.compress(payload)
    assert packed.startswith(b'BZh9')
    return (b'BX001' + _record(_item(b'installName', name.encode() + b'\x00'))
            + b'BRITONLEAPDIG003\x00' + struct.pack('<I', len(payload)) + packed[4:])


SAMPLE_LETTERS = [
    ('Upper A 3 Inch.pes', 'a', 240.0, 700.0, 0.0),
    ('Upper B 3 Inch.pes', 'b', 180.0, 700.0, 0.0),
    ('Lower a 3 Inch.pes', 'a', 180.0, 450.0, 0.0),
    ('Lower y 3 Inch.pes', 'y', 120.0, 700.0, 250.0),
    ('Number 1 3 Inch.pes', '1', 60.0, 700.0, 0.0),
    ('Bonus Exclamation 3 Inch.pes', '!', 120.0, 700.0, 0.0),
]


class TestBxFont(BaseCase):

    def test_character_from_name(self):
        self.assertEqual(bx.character_from_name('Upper A 3 Inch.pes', 'a'), 'A')
        self.assertEqual(bx.character_from_name('Lower Q 3 Inch.pes', 'q'), 'q')
        self.assertEqual(bx.character_from_name('Number 7 3 Inch.pes'), '7')
        self.assertEqual(bx.character_from_name('Bonus Dollar 3 Inch.pes'), '$')
        self.assertEqual(bx.character_from_name('Bonus And 3 Inch.pes'), '&')
        self.assertEqual(bx.character_from_name('Bonus Question 3 Inch.pes'), '?')
        self.assertEqual(bx.character_from_name('uc_b.pes'), 'B')
        self.assertEqual(bx.character_from_name('K.pes'), 'K')
        self.assertEqual(bx.character_from_name('strange name.pes', 'z'), 'z')

    def test_read_bx(self):
        font = bx.read_bx(make_bx(SAMPLE_LETTERS))
        self.assertEqual(font.name, 'Test Font')
        self.assertEqual(''.join(g.character for g in font.glyphs), 'ABay1!')
        by_char = {g.character: g for g in font.glyphs}
        self.assertAlmostEqual(by_char['A'].width, 240, delta=1)
        self.assertAlmostEqual(by_char['A'].height, 700, delta=2)
        self.assertEqual(by_char['A'].descent, 0)
        self.assertAlmostEqual(by_char['y'].descent, 250, delta=1)
        # From the bottom left corner, Y down: the letter is at negative Y.
        ys = [c[1] for c in by_char['A'].commands]
        self.assertAlmostEqual(max(ys), 0, delta=1)
        self.assertAlmostEqual(min(ys), -700, delta=2)
        # A move starts each column.
        self.assertEqual(sum(1 for c in by_char['!'].commands if c[2] == pes.JUMP), 2)

    def test_not_a_font(self):
        with self.assertRaises(bx.BxError):
            bx.read_bx(b'BRITONLEAPBE015BE\x00' + b'\x00' * 100)
        with self.assertRaises(bx.BxError):
            bx.read_bx(b'BX001' + _record(_item(b'installName', b'Empty\x00')))


class TestLettering(BaseCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        font = bx.read_bx(make_bx(SAMPLE_LETTERS))
        cls.letters = {g.character: lettering.Letter(g.commands, g.width, g.height, g.descent) for g in font.glyphs}

    def _box(self, commands):
        points = [c for c in commands if c[2] == pes.STITCH]
        return (min(p[0] for p in points), min(p[1] for p in points),
                max(p[0] for p in points), max(p[1] for p in points))

    def test_set_text(self):
        result = lettering.set_text(self.letters, 700, 'AB', lettering.Style(letter_spacing_mm=2))
        left, top, right, bottom = self._box(result.commands)
        self.assertAlmostEqual(right - left, 240 + 20 + 180, delta=3)
        self.assertAlmostEqual(bottom - top, 700, delta=3)
        # Centred on the origin, the capitals' middle on it too.
        self.assertAlmostEqual((left + right) / 2, 0, delta=3)
        self.assertAlmostEqual((top + bottom) / 2, 0, delta=3)
        self.assertEqual(result.fill, [])

    def test_size_fit_and_place(self):
        half = lettering.set_text(self.letters, 700, 'A', lettering.Style(height_mm=35))
        left, top, right, bottom = self._box(half.commands)
        self.assertAlmostEqual(bottom - top, 350, delta=3)
        self.assertAlmostEqual(half.scale, 0.5)
        fitted = lettering.set_text(self.letters, 700, 'AAAA', lettering.Style(max_width_mm=100))
        left, top, right, bottom = self._box(fitted.commands)
        self.assertLessEqual(right - left, 1002)
        moved = lettering.set_text(self.letters, 700, 'A', lettering.Style(align='left', x_mm=10, y_mm=20),
                                   origin=(100, 100))
        left, top, right, bottom = self._box(moved.commands)
        self.assertAlmostEqual(left, 200, delta=3)
        self.assertAlmostEqual((top + bottom) / 2, 100 - 200, delta=3)

    def test_descender(self):
        result = lettering.set_text(self.letters, 700, 'ay', lettering.Style(align='left'))
        a = [c for c in result.commands[:len(self.letters['a'].commands)] if c[2] == pes.STITCH]
        y = [c for c in result.commands[len(self.letters['a'].commands):] if c[2] == pes.STITCH]
        # The y hangs 25 mm below the a's baseline.
        self.assertAlmostEqual(max(p[1] for p in y) - max(p[1] for p in a), 250, delta=3)

    def test_rotation(self):
        result = lettering.set_text(self.letters, 700, 'AB', lettering.Style(rotation=90))
        left, top, right, bottom = self._box(result.commands)
        self.assertAlmostEqual(right - left, 700, delta=4)
        self.assertAlmostEqual(bottom - top, 240 + 10 + 180, delta=4)
        first = next(c for c in result.commands if c[2] == pes.STITCH)
        self.assertGreater(first[1], 0)  # reads upwards: A is at the bottom (Y down)

    def test_missing_character(self):
        with self.assertRaises(lettering.LetteringError):
            lettering.set_text(self.letters, 700, 'AZ', lettering.Style())

    def test_fill_behind(self):
        result = lettering.set_text(self.letters, 700, 'A!', lettering.Style(fill_margin_mm=3))
        self.assertTrue(result.fill)
        text_box = self._box(result.commands)
        fill_box = self._box(result.fill)
        self.assertLess(fill_box[0], text_box[0] - 15)
        self.assertGreater(fill_box[2], text_box[2] + 15)
        blocks, threads = lettering.merge([
            (result.fill, {'name': 'Navy', 'hex': '#2a3f8f'}),
            (result.commands, {'name': 'White', 'hex': '#ffffff'}),
        ])
        design = pes.read_pes(pes.write_pes(blocks, threads))
        self.assertEqual([c['name'] for c in design.colors], ['Navy', 'White'])

    def test_merge_same_thread(self):
        thread = {'name': 'Navy', 'hex': '#2a3f8f'}
        one = lettering.set_text(self.letters, 700, 'A', lettering.Style())
        two = lettering.set_text(self.letters, 700, 'B', lettering.Style(x_mm=80))
        blocks, threads = lettering.merge([(one.commands, thread), (two.commands, dict(thread))])
        self.assertEqual(len(blocks), 1)
        self.assertEqual(len(threads), 1)


@tagged('post_install', '-at_install')
class TestNameTemplates(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.font = cls.env['embroidery.font'].create({
            'font_file': base64.b64encode(make_bx(SAMPLE_LETTERS)),
            'font_filename': 'Test Font.bx',
        })
        cls.template = cls.env['embroidery.design'].create({
            'name': 'Rings',
            'is_template': True,
            'design_file': base64.b64encode(make_pes(SAMPLE_BLOCKS)),
            'design_filename': 'rings.pes',
            'text_field_ids': [(0, 0, {
                'name': 'Name', 'sample_text': 'Ay', 'font_id': cls.font.id, 'height_mm': 35,
                'color_hex': 'fff', 'y_mm': 40,
            })],
        })
        cls.field = cls.template.text_field_ids

    def test_font(self):
        self.assertEqual(self.font.name, 'Test Font')
        self.assertEqual(self.font.glyph_count, 6)
        self.assertEqual(self.font.characters, 'ABay1!')
        self.assertAlmostEqual(self.font.reference_height_mm, 70, delta=0.3)
        self.assertTrue(self.font.preview)
        self.assertTrue(self.font.glyph_ids[0].preview)
        self.assertEqual(self.font.glyph_ids.filtered(lambda g: g.character == 'y').descent_mm, 25)

    def test_bad_font(self):
        with self.assertRaises(UserError):
            self.env['embroidery.font'].create({'name': 'Bad', 'font_file': base64.b64encode(b'not a font')})

    def test_template(self):
        self.assertEqual(self.field.color_hex, '#ffffff')
        definition = self.template.text_properties_definition
        self.assertEqual([(d['name'], d['string']) for d in definition], [('text_%d' % self.field.id, 'Name')])
        # The picture shows the sample text, not only the template's stitches.
        self.assertTrue(self.template.image_1920)
        self.assertEqual(self.template.stitch_count, 150)  # the template's own file is untouched

    def test_design_from_template(self):
        design = self.env['embroidery.design'].create({
            'name': 'Tony',
            'template_id': self.template.id,
            'text_properties': {'text_%d' % self.field.id: 'AB1'},
        })
        self.assertTrue(design.design_file)
        self.assertEqual(design.design_filename, 'Tony.pes')
        self.assertGreater(design.stitch_count, 100)
        names = design.color_ids.sorted('sequence').mapped('name')
        self.assertEqual(names[0], 'Name')  # stitched before the template
        self.assertEqual(design.color_ids.sorted('sequence')[0].color_hex, '#ffffff')
        stitches = design.stitch_count
        design.text_properties = {'text_%d' % self.field.id: 'AB1AB1'}
        self.assertGreater(design.stitch_count, stitches)
        self.assertEqual(self.template.template_design_count, 1)

    def test_fill_and_thread_product(self):
        category = self.env['product.category'].create({'name': 'Threads', 'is_thread': True})
        navy = self.env['product.product'].create({
            'name': 'Navy', 'categ_id': category.id, 'thread_name': 'Navy', 'thread_color': '#1a2a60',
            'default_code': '1843'})
        self.field.write({'fill_behind': True, 'fill_product_id': navy.id, 'stitch_before_template': False})
        design = self.env['embroidery.design'].create({
            'name': 'Filled', 'template_id': self.template.id,
            'text_properties': {'text_%d' % self.field.id: 'Ay'},
        })
        lines = design.color_ids.sorted('sequence')
        self.assertEqual(lines[-2].product_id, navy)  # fill, then the letters, after the template
        self.assertEqual(lines[-1].name, 'Name')

    def test_missing_character(self):
        with self.assertRaises(UserError):
            self.env['embroidery.design'].create({
                'name': 'Zed', 'template_id': self.template.id,
                'text_properties': {'text_%d' % self.field.id: 'Zed'},
            })

    def test_text_only_template(self):
        template = self.env['embroidery.design'].create({
            'name': 'Just a name', 'is_template': True,
            'text_field_ids': [(0, 0, {'name': 'Name', 'sample_text': 'Ay', 'font_id': self.font.id})],
        })
        design = self.env['embroidery.design'].create({
            'name': 'Amy', 'template_id': template.id,
            'text_properties': {'text_%d' % template.text_field_ids.id: 'Ay!'},
        })
        self.assertEqual(len(design.color_ids), 1)
        self.assertAlmostEqual(design.height_mm, 95, delta=1.5)  # 70 mm capitals + 25 mm tail

    def test_template_rules(self):
        from odoo.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            self.env['embroidery.design'].create({
                'name': 'Bad', 'is_template': True, 'template_id': self.template.id,
            })
