from odoo import api, fields, models
from odoo.exceptions import ValidationError

BRIX_PER_BAUME = 1.8


class VineyardSample(models.Model):
    """Berries picked from a block and measured, to decide when to harvest it."""
    _name = 'vineyard.sample'
    _description = 'Ripeness Sample'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(string='Reference', readonly=True, copy=False, index=True, default='/')
    active = fields.Boolean(default=True)
    block_id = fields.Many2one(
        'vineyard.block', string='Block', required=True, ondelete='restrict', index=True, tracking=True)
    vineyard_id = fields.Many2one(related='block_id.vineyard_id', store=True, index=True)
    variety_id = fields.Many2one(related='block_id.variety_id', string='Variety', store=True)
    company_id = fields.Many2one(related='block_id.company_id', store=True, index=True)
    user_id = fields.Many2one(
        'res.users', string='Sampled By', default=lambda self: self.env.user, tracking=True, index=True,
        domain=[('share', '=', False)])
    date = fields.Datetime(string='Sampled At', required=True, default=fields.Datetime.now, tracking=True)
    vintage = fields.Date(compute='_compute_vintage', store=True, index=True)
    rows = fields.Char(string='Rows Sampled')
    berry_count = fields.Integer(string='Berries Sampled')
    berry_weight = fields.Float(string='Average Berry Weight (g)', digits=(6, 2), aggregator='avg')
    brix = fields.Float(string='Sugar (°Brix)', digits=(5, 1), aggregator='avg', tracking=True)
    baume = fields.Float(
        string='Sugar (°Baumé)', digits=(5, 1), aggregator='avg', compute='_compute_baume', store=True,
        help='Worked out from °Brix (÷ 1.8). One degree Baumé ferments to roughly 1% alcohol.')
    ph = fields.Float(string='pH', digits=(4, 2), aggregator='avg', tracking=True)
    titratable_acidity = fields.Float(string='Titratable Acidity (g/L)', digits=(5, 1), aggregator='avg', tracking=True)
    yan = fields.Float(
        string='YAN (mg/L)', digits=(6, 0), aggregator='avg', help='Yeast assimilable nitrogen.')
    flavour_notes = fields.Text(string='Flavour and Appearance', help='Taste, seed and skin colour, tannins.')

    @api.depends('brix')
    def _compute_baume(self):
        for sample in self:
            sample.baume = sample.brix / BRIX_PER_BAUME

    @api.depends('date', 'company_id')
    def _compute_vintage(self):
        for sample in self:
            day = sample.date and fields.Datetime.context_timestamp(sample, sample.date).date()
            sample.vintage = (sample.company_id or self.env.company)._vineyard_vintage(day)

    @api.depends('name', 'block_id')
    def _compute_display_name(self):
        for sample in self:
            sample.display_name = f'{sample.name} {sample.block_id.sudo().display_name or ""}'.strip()

    @api.constrains('brix', 'ph', 'titratable_acidity', 'yan', 'berry_weight', 'berry_count')
    def _check_readings(self):
        for sample in self:
            if not 0 <= sample.brix <= 50:
                raise ValidationError(self.env._('Sugar must be between 0 and 50 °Brix.'))
            if sample.ph and not 2 <= sample.ph <= 5:
                raise ValidationError(self.env._('The pH of grapes must be between 2 and 5.'))
            if min(sample.titratable_acidity, sample.yan, sample.berry_weight, sample.berry_count) < 0:
                raise ValidationError(self.env._('Sample readings cannot be negative.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('vineyard.sample') or '/'
        return super().create(vals_list)
