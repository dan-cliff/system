# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from ..lib import lettering
from .embroidery_design import ALIGNMENTS
from .product import normalise_hex


class EmbroideryDesignText(models.Model):
    """A text field of a name template: where and how the text typed on each
    design made from the template is stitched."""
    _name = 'embroidery.design.text'
    _description = 'Embroidery Template Text Field'
    _order = 'template_id, sequence, id'

    template_id = fields.Many2one('embroidery.design', string='Template', required=True,
                                  ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string='Label', required=True, default=lambda self: _('Name'),
                       help='What the text is, e.g. Name or Date. Designs made from the template '
                            'ask for it by this label.')
    sample_text = fields.Char(string='Sample Text', default=lambda self: _('Sample'),
                              help='Shown in the template\'s picture, to check the size and place.')
    font_id = fields.Many2one('embroidery.font', string='Font', required=True, ondelete='restrict')
    height_mm = fields.Float(
        string='Letter Height (mm)', digits=(16, 1),
        help='Height of the capitals (compared with the font\'s Font Size). Leave at 0 to stitch the '
             'font at the size it was digitised. Fonts stitch best within about 20% of their own size.')
    max_width_mm = fields.Float(
        string='Fit Within Width (mm)', digits=(16, 1),
        help='Longer text is made smaller to fit this width. Leave at 0 for no limit.')
    align = fields.Selection(
        ALIGNMENTS, string='Alignment', required=True, default=lettering.ALIGN_CENTRE,
        help='Which end of the text sits on its position: left, centre or right.')
    x_mm = fields.Float(string='Across (mm)', digits=(16, 1),
                        help='Position from the middle of the template, to the right.')
    y_mm = fields.Float(string='Up (mm)', digits=(16, 1),
                        help='Position of the middle of the capitals from the middle of the template, '
                             'upwards.')
    rotation = fields.Float(string='Rotation (°)', digits=(16, 0),
                            help='Degrees anticlockwise: 90 runs the text upwards.')
    stitch_before_template = fields.Boolean(
        string='Stitch Before the Template', default=True,
        help='Stitch the text (and its fill) before the template\'s own stitches, so the template is '
             'on top where they overlap. Untick to stitch it last, on top.')
    product_id = fields.Many2one(
        'product.product', string='Thread', domain=[('is_thread', '=', True)], ondelete='restrict',
        help='The thread product the text is stitched in.')
    color_hex = fields.Char(string='Thread Colour', size=7, default='#000000',
                           help='The colour used when no thread product is chosen.')
    fill_behind = fields.Boolean(
        string='Fill Behind the Text',
        help='Stitch a fill covering the letters and a margin around them first, like a patch.')
    fill_margin_mm = fields.Float(string='Fill Margin (mm)', digits=(16, 1), default=3.0,
                                  help='How far the fill reaches around the letters.')
    fill_angle = fields.Float(string='Fill Angle (°)', digits=(16, 0), default=45.0,
                              help='Direction of the fill rows, in degrees anticlockwise from horizontal.')
    fill_product_id = fields.Many2one(
        'product.product', string='Fill Thread', domain=[('is_thread', '=', True)], ondelete='restrict')
    fill_color_hex = fields.Char(string='Fill Colour', size=7, default='#2a3f8f',
                                 help='The fill\'s colour when no thread product is chosen.')

    @api.constrains('height_mm', 'max_width_mm', 'fill_margin_mm', 'color_hex', 'fill_color_hex')
    def _check_values(self):
        for field in self:
            if not 0 <= field.height_mm <= 400:
                raise ValidationError(_('Letter Height must be between 0 and 400 mm.'))
            if not 0 <= field.max_width_mm <= 1000:
                raise ValidationError(_('Fit Within Width must be between 0 and 1000 mm.'))
            if field.fill_behind and not 0.5 <= field.fill_margin_mm <= 30:
                raise ValidationError(_('Fill Margin must be between 0.5 and 30 mm.'))
            for value in (field.color_hex, field.fill_color_hex):
                if value and not normalise_hex(value):
                    raise ValidationError(_('%s is not a hex colour code such as #1a2b3c.', value))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._normalise(vals)
        fields_ = super().create(vals_list)
        fields_._template_changed()
        return fields_

    def write(self, vals):
        self._normalise(vals)
        res = super().write(vals)
        self._template_changed()
        return res

    def unlink(self):
        templates = self.template_id
        res = super().unlink()
        templates._draw_template_preview()
        return res

    @api.model
    def _normalise(self, vals):
        for key in ('color_hex', 'fill_color_hex'):
            if vals.get(key):
                vals[key] = normalise_hex(vals[key]) or vals[key]

    def _template_changed(self):
        if not self.env.context.get('embroidery_template_batch'):
            self.template_id._draw_template_preview()

    def _thread(self, fill=False):
        product = self.fill_product_id if fill else self.product_id
        if product and product.thread_color:
            return product._embroidery_thread_info()
        colour = (self.fill_color_hex if fill else self.color_hex) or '#000000'
        name = product.display_name if product else (_('%s Fill', self.name) if fill else self.name)
        thread = {'name': name, 'hex': normalise_hex(colour) or '#000000', 'catalog': '', 'brand': ''}
        if product:
            thread['product_id'] = product.id
        return thread

    def _style(self):
        self.ensure_one()
        font = self.font_id
        return lettering.Style(
            height_mm=self.height_mm, letter_spacing_mm=font.letter_spacing_mm, space_mm=font.space_width_mm,
            align=self.align, x_mm=self.x_mm, y_mm=self.y_mm, rotation=self.rotation,
            max_width_mm=self.max_width_mm, fill_margin_mm=self.fill_margin_mm if self.fill_behind else 0.0,
            fill_angle=self.fill_angle)

    def _stitch(self, text, origin):
        """[(commands, thread)] stitching ``text``: the fill behind it (if
        any), then the letters."""
        self.ensure_one()
        font = self.font_id
        try:
            result = lettering.set_text(font._letters(), font.reference_height_mm * 10, text, self._style(), origin)
        except lettering.LetteringError as error:
            raise UserError(_('"%(text)s" cannot be stitched in %(font)s: %(error)s It has these characters: '
                              '%(chars)s',
                              text=text, font=font.name, error=error, chars=font.characters))
        parts = []
        if result.fill:
            parts.append((result.fill, self._thread(fill=True)))
        parts.append((result.commands, self._thread()))
        return parts
