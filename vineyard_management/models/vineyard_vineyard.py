from odoo import api, fields, models


class Vineyard(models.Model):
    """A site where vines grow, divided into blocks."""
    _name = 'vineyard.vineyard'
    _description = 'Vineyard'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'name, id'
    _rec_names_search = ['name', 'code']

    name = fields.Char(required=True, tracking=True)
    code = fields.Char(required=True, tracking=True, help='Short code, used in block names and lot numbers, e.g. "HV".')
    active = fields.Boolean(default=True)
    responsible_person_id = fields.Many2one(
        'res.users', string='Responsible Person', default=lambda self: self.env.user, tracking=True, index=True,
        domain=[('share', '=', False)])
    company_id = fields.Many2one(
        'res.company', string='Company', required=True, index=True, default=lambda self: self.env.company,
        tracking=True)
    region_id = fields.Many2one('vineyard.region', string='Wine Region', ondelete='restrict', tracking=True)
    address = fields.Text()
    latitude = fields.Float(digits=(10, 7))
    longitude = fields.Float(digits=(10, 7))
    elevation = fields.Integer(string='Elevation (m)')
    total_area = fields.Float(string='Total Area (ha)', digits=(12, 3), tracking=True)
    notes = fields.Html()

    block_ids = fields.One2many('vineyard.block', 'vineyard_id', string='Blocks')
    block_count = fields.Integer(compute='_compute_block_totals')
    block_area = fields.Float(string='Area in Blocks (ha)', compute='_compute_block_totals', digits=(12, 3))
    vine_count = fields.Integer(string='Vines', compute='_compute_block_totals')

    _code_uniq = models.Constraint('UNIQUE(company_id, code)', 'Another vineyard already uses this code.')

    @api.depends('block_ids.area', 'block_ids.vine_count')
    def _compute_block_totals(self):
        for vineyard in self:
            vineyard.block_count = len(vineyard.block_ids)
            vineyard.block_area = sum(vineyard.block_ids.mapped('area'))
            vineyard.vine_count = sum(vineyard.block_ids.mapped('vine_count'))

    def action_open_blocks(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Blocks'),
            'res_model': 'vineyard.block',
            'view_mode': 'list,kanban,form',
            'domain': [('vineyard_id', '=', self.id)],
            'context': {'default_vineyard_id': self.id},
        }
