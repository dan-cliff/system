# -*- coding: utf-8 -*-
import base64
import logging
import statistics

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from ..lib import bx, lettering, pes

_logger = logging.getLogger(__name__)

PREVIEW_THREAD = {'name': 'Navy', 'hex': '#2a3f8f'}


class EmbroideryFont(models.Model):
    _name = 'embroidery.font'
    _description = 'Embroidery Lettering Font'
    _order = 'sequence, name'

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    font_file = fields.Binary(string='BX Font File', attachment=True, required=True,
                              help='An Embrilliance .bx keyboard font made from stitch files, as sold by '
                                   'embroidery font shops. Its letters are read out of the file.')
    font_filename = fields.Char(string='File Name')
    notes = fields.Text(string='Licence Notes', help='The copyright and usage terms stored in the font.')
    glyph_ids = fields.One2many('embroidery.font.glyph', 'font_id', string='Letters')
    glyph_count = fields.Integer(compute='_compute_glyph_info', string='Letters Count')
    characters = fields.Char(compute='_compute_glyph_info', string='Characters')
    reference_height_mm = fields.Float(
        string='Font Size (mm)', digits=(16, 1), compute='_compute_reference_height', store=True,
        help='The height of the capitals as digitised (the middle one, as swashes vary; of all letters '
             'when there are no capitals). Letter heights on templates are measured the same way.')
    letter_spacing_mm = fields.Float(
        string='Letter Spacing (mm)', default=1.0, digits=(16, 1),
        help='Gap between letters at the font\'s own size; it grows and shrinks with the letters.')
    space_width_mm = fields.Float(
        string='Space Width (mm)', digits=(16, 1),
        help='Width of a space at the font\'s own size. Leave at 0 for about a third of the font size.')
    preview = fields.Binary(string='Preview', attachment=True, readonly=True)

    @api.depends('glyph_ids.character')
    def _compute_glyph_info(self):
        for font in self:
            glyphs = font.glyph_ids.sorted('sequence')
            font.glyph_count = len(glyphs)
            font.characters = ''.join(glyphs.mapped('character'))

    @api.depends('glyph_ids.character', 'glyph_ids.height_mm', 'glyph_ids.descent_mm')
    def _compute_reference_height(self):
        for font in self:
            glyphs = font.glyph_ids.filtered('character')
            chosen = glyphs.filtered(lambda g: g.character.isupper()) or glyphs
            heights = sorted(g.height_mm - g.descent_mm for g in chosen)
            font.reference_height_mm = statistics.median(heights) if heights else 0.0

    @api.constrains('letter_spacing_mm', 'space_width_mm')
    def _check_spacing(self):
        for font in self:
            if not -20 <= font.letter_spacing_mm <= 50:
                raise ValidationError(_('Letter Spacing must be between -20 and 50 mm.'))
            if not 0 <= font.space_width_mm <= 200:
                raise ValidationError(_('Space Width must be between 0 and 200 mm.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') and vals.get('font_filename'):
                vals['name'] = vals['font_filename'].rsplit('.', 1)[0]
        fonts = super().create(vals_list)
        fonts._read_font_file()
        return fonts

    def write(self, vals):
        res = super().write(vals)
        if 'font_file' in vals:
            self._read_font_file()
        elif {'letter_spacing_mm', 'space_width_mm'} & set(vals):
            self._draw_preview()
        return res

    def _read_font_file(self):
        """Replace the letters with the ones in the .bx file."""
        for font in self:
            data = base64.b64decode(font.with_context(bin_size=False).font_file or b'')
            try:
                parsed = bx.read_bx(data)
            except bx.BxError as error:
                raise UserError(_('%(file)s could not be read: %(error)s',
                                  file=font.font_filename or font.name, error=error))
            glyphs = []
            seen = set()
            for number, glyph in enumerate(parsed.glyphs, start=1):
                glyphs.append(fields.Command.create({
                    'sequence': number,
                    'character': glyph.character if glyph.character not in seen else '',
                    'source_name': glyph.source,
                    'width_mm': glyph.width / 10,
                    'height_mm': glyph.height / 10,
                    'descent_mm': glyph.descent / 10,
                    'stitch_data': [[c[0], c[1], 0 if c[2] == pes.STITCH else 1] for c in glyph.commands],
                }))
                seen.add(glyph.character)
            values = {'glyph_ids': [fields.Command.clear()] + glyphs}
            if parsed.notes:
                values['notes'] = parsed.notes
            if parsed.name and (not font.name or font.name == (font.font_filename or '').rsplit('.', 1)[0]):
                values['name'] = parsed.name
            super(EmbroideryFont, font).write(values)
            font.glyph_ids._draw_preview()
            font._draw_preview()

    def _letters(self):
        """{character: lettering.Letter} of the font's letters."""
        self.ensure_one()
        letters = {}
        for glyph in self.glyph_ids.sorted('sequence'):
            if glyph.character and glyph.character not in letters:
                letters[glyph.character] = glyph._letter()
        return letters

    def _sample_text(self):
        self.ensure_one()
        available = set(self.glyph_ids.mapped('character'))
        for sample in ('Abc 123', 'Abc', 'abc', 'ABC'):
            if all(c in available or c == ' ' for c in sample):
                return sample
        return ''.join(self.glyph_ids.sorted('sequence')[:5].mapped('character'))

    def _draw_preview(self):
        for font in self:
            preview = False
            if font.glyph_ids:
                try:
                    letters = font._letters()
                    text = font._sample_text()
                    result = lettering.set_text(
                        letters, font.reference_height_mm * 10, text,
                        lettering.Style(letter_spacing_mm=font.letter_spacing_mm, space_mm=font.space_width_mm))
                    blocks, threads = lettering.merge([(result.commands, PREVIEW_THREAD)])
                    preview = base64.b64encode(pes.read_pes(pes.write_pes(blocks, threads)).preview_png(512))
                except (lettering.LetteringError, pes.PesError):
                    _logger.exception('Could not draw the preview of font %s', font.id)
            super(EmbroideryFont, font).write({'preview': preview})


class EmbroideryFontGlyph(models.Model):
    _name = 'embroidery.font.glyph'
    _description = 'Embroidery Font Letter'
    _order = 'font_id, sequence, id'
    _rec_name = 'character'
    _bulk_update_exclude = ('character',)  # one letter per character

    font_id = fields.Many2one('embroidery.font', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    character = fields.Char(
        size=1, help='The key this letter is typed with. Read from the name of the stitch file the font '
                     'was made from ("Upper A" is A); correct it here if it came out wrong. Letters '
                     'without a character are not used.')
    source_name = fields.Char(string='Stitch File', readonly=True)
    width_mm = fields.Float(string='Width (mm)', digits=(16, 1), readonly=True)
    height_mm = fields.Float(string='Height (mm)', digits=(16, 1), readonly=True)
    descent_mm = fields.Float(
        string='Drop Below Baseline (mm)', digits=(16, 1),
        help='How far the letter hangs below the line the others stand on (the tail of a g or y).')
    stitch_data = fields.Json(string='Stitches')
    stitch_count = fields.Integer(compute='_compute_stitch_count', string='Stitches Count')
    preview = fields.Binary(string='Preview', attachment=True, readonly=True)

    @api.depends('stitch_data')
    def _compute_stitch_count(self):
        for glyph in self:
            glyph.stitch_count = sum(1 for c in glyph.stitch_data or [] if not c[2])

    @api.constrains('descent_mm', 'height_mm')
    def _check_descent(self):
        for glyph in self:
            if glyph.descent_mm < 0 or glyph.descent_mm > glyph.height_mm:
                raise ValidationError(_('A letter cannot drop below the baseline by less than 0 or '
                                        'by more than its height.'))

    @api.constrains('character', 'font_id')
    def _check_unique_character(self):
        for glyph in self.filtered('character'):
            same = glyph.font_id.glyph_ids.filtered(lambda g: g.character == glyph.character)
            if len(same) > 1:
                raise ValidationError(_('The font %(font)s already has a letter for "%(char)s".',
                                        font=glyph.font_id.name, char=glyph.character))

    def write(self, vals):
        res = super().write(vals)
        if {'character', 'descent_mm'} & set(vals):
            self.font_id._draw_preview()
        return res

    def _letter(self):
        self.ensure_one()
        commands = [(c[0], c[1], pes.STITCH if not c[2] else pes.JUMP) for c in self.stitch_data or []]
        return lettering.Letter(commands, self.width_mm * 10, self.height_mm * 10, self.descent_mm * 10)

    def _draw_preview(self):
        for glyph in self:
            preview = False
            letter = glyph._letter()
            if letter.commands:
                try:
                    blocks, threads = lettering.merge([(letter.commands, PREVIEW_THREAD)])
                    preview = base64.b64encode(pes.read_pes(pes.write_pes(blocks, threads)).preview_png(128))
                except pes.PesError:
                    _logger.exception('Could not draw letter %s', glyph.id)
            glyph.preview = preview
