from odoo import api, fields, models
from odoo.exceptions import ValidationError

# Workflow state: buttons and filters depend on these values.
BLOCK_STATES = [
    ('planned', 'Planned'),
    ('planted', 'Planted'),
    ('producing', 'Producing'),
    ('retired', 'Retired'),
]


class VineyardBlock(models.Model):
    """An area of a vineyard planted and managed as one."""
    _name = 'vineyard.block'
    _description = 'Vineyard Block'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'vineyard_id, code, id'
    _rec_names_search = ['name', 'code', 'vineyard_id.name']

    name = fields.Char(required=True, tracking=True)
    code = fields.Char(required=True, tracking=True, help='Short code within the vineyard, e.g. "B1".')
    active = fields.Boolean(default=True)
    state = fields.Selection(
        BLOCK_STATES, string='Status', default='planned', required=True, tracking=True, copy=False, index=True)
    vineyard_id = fields.Many2one(
        'vineyard.vineyard', string='Vineyard', required=True, ondelete='restrict', index=True, tracking=True)
    company_id = fields.Many2one(related='vineyard_id.company_id', store=True, index=True)
    responsible_person_id = fields.Many2one(
        'res.users', string='Responsible Person', default=lambda self: self.env.user, tracking=True, index=True,
        domain=[('share', '=', False)])

    area = fields.Float(string='Area (ha)', digits=(12, 3), tracking=True)
    variety_id = fields.Many2one('vineyard.variety', string='Variety', ondelete='restrict', tracking=True, index=True)
    clone_id = fields.Many2one(
        'vineyard.clone', string='Clone', ondelete='restrict', tracking=True,
        domain="['|', ('variety_id', '=', False), ('variety_id', '=', variety_id)]")
    rootstock_id = fields.Many2one('vineyard.rootstock', string='Rootstock', ondelete='restrict', tracking=True)
    soil_type_id = fields.Many2one('vineyard.soil.type', string='Soil Type', ondelete='restrict')
    trellis_id = fields.Many2one('vineyard.trellis', string='Trellis System', ondelete='restrict')
    irrigation_id = fields.Many2one('vineyard.irrigation', string='Irrigation', ondelete='restrict')
    row_orientation = fields.Char(string='Row Orientation', help='The direction the rows run, e.g. "North to south".')
    row_spacing = fields.Float(string='Row Spacing (m)', digits=(6, 2))
    vine_spacing = fields.Float(string='Vine Spacing (m)', digits=(6, 2))
    vine_capacity = fields.Integer(
        string='Vines at This Spacing', compute='_compute_vine_capacity', store=True,
        help='How many vines the area holds at the row and vine spacing.')
    notes = fields.Html()

    row_ids = fields.One2many('vineyard.block.row', 'block_id', string='Rows', copy=True)
    row_count = fields.Integer(string='Number of Rows', compute='_compute_row_count')
    planting_ids = fields.One2many('vineyard.planting', 'block_id', string='Plantings')
    vine_count = fields.Integer(
        string='Vines', compute='_compute_vines', store=True,
        help='Vines planted, less the vines lost or removed.')
    year_planted = fields.Date(
        string='Year Planted', compute='_compute_vines', store=True, help='The year of the first planting.')

    inspection_ids = fields.One2many('vineyard.inspection', 'block_id', string='Inspections')
    observation_ids = fields.One2many('vineyard.observation', 'block_id', string='Observations')
    sample_ids = fields.One2many('vineyard.sample', 'block_id', string='Ripeness Samples')
    harvest_ids = fields.One2many('vineyard.harvest', 'block_id', string='Harvests')
    inspection_count = fields.Integer(compute='_compute_counts')
    observation_count = fields.Integer(compute='_compute_counts')
    sample_count = fields.Integer(compute='_compute_counts')
    harvest_count = fields.Integer(compute='_compute_counts')

    _code_uniq = models.Constraint('UNIQUE(vineyard_id, code)', 'Another block of this vineyard already uses this code.')

    @api.depends('name', 'code', 'vineyard_id.code')
    def _compute_display_name(self):
        for block in self:
            codes = '-'.join(code for code in (block.vineyard_id.sudo().code, block.code) if code)
            block.display_name = f'{codes} {block.name or ""}'.strip()

    @api.depends('area', 'row_spacing', 'vine_spacing')
    def _compute_vine_capacity(self):
        for block in self:
            spacing = block.row_spacing * block.vine_spacing
            block.vine_capacity = int(block.area * 10000 / spacing) if spacing > 0 else 0

    @api.depends('row_ids')
    def _compute_row_count(self):
        for block in self:
            block.row_count = len(block.row_ids)

    @api.depends('planting_ids.state', 'planting_ids.quantity', 'planting_ids.type_id.effect', 'planting_ids.date')
    def _compute_vines(self):
        for block in self:
            done = block.planting_ids.filtered(lambda p: p.state == 'done')
            added = done.filtered(lambda p: p.type_id.effect == 'add')
            block.vine_count = sum(added.mapped('quantity')) - sum((done - added).mapped('quantity'))
            first = min(added.filtered('date').mapped('date'), default=False)
            block.year_planted = first and first.replace(month=1, day=1)

    @api.depends('inspection_ids', 'observation_ids', 'sample_ids', 'harvest_ids')
    def _compute_counts(self):
        for block in self:
            block.inspection_count = len(block.inspection_ids)
            block.observation_count = len(block.observation_ids)
            block.sample_count = len(block.sample_ids)
            block.harvest_count = len(block.harvest_ids)

    @api.constrains('area', 'row_spacing', 'vine_spacing')
    def _check_measurements(self):
        for block in self:
            if min(block.area, block.row_spacing, block.vine_spacing) < 0:
                raise ValidationError(self.env._('The area and spacings of a block cannot be negative.'))

    @api.onchange('variety_id')
    def _onchange_variety_id(self):
        if self.clone_id.variety_id and self.clone_id.variety_id != self.variety_id:
            self.clone_id = False

    def action_retire(self):
        self.write({'state': 'retired'})

    def action_reactivate(self):
        for block in self:
            harvested = block.sudo().harvest_ids.filtered(lambda h: h.state == 'done')
            block.state = 'producing' if harvested else 'planted' if block.vine_count else 'planned'

    def _open_related(self, model, name):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': name,
            'res_model': model,
            'view_mode': 'list,form',
            'domain': [('block_id', '=', self.id)],
            'context': {'default_block_id': self.id, 'default_vineyard_id': self.vineyard_id.id},
        }

    def action_open_plantings(self):
        return self._open_related('vineyard.planting', self.env._('Plantings'))

    def action_open_inspections(self):
        return self._open_related('vineyard.inspection', self.env._('Inspections'))

    def action_open_observations(self):
        return self._open_related('vineyard.observation', self.env._('Observations'))

    def action_open_samples(self):
        return self._open_related('vineyard.sample', self.env._('Ripeness Samples'))

    def action_open_harvests(self):
        return self._open_related('vineyard.harvest', self.env._('Harvests'))


class VineyardBlockRow(models.Model):
    _name = 'vineyard.block.row'
    _description = 'Vineyard Row'
    _order = 'block_id, sequence, id'

    block_id = fields.Many2one('vineyard.block', string='Block', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='block_id.company_id', store=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string='Row', required=True, help='The row\'s number or name.')
    length = fields.Float(string='Length (m)', digits=(8, 1))
    vine_positions = fields.Integer(string='Vine Positions')
    notes = fields.Char()

    _name_uniq = models.Constraint('UNIQUE(block_id, name)', 'This block already has a row with this name.')
