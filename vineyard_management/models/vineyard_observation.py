from odoo import api, fields, models


class VineyardObservation(models.Model):
    """Something noticed in the vineyard between inspections (frost, birds, a broken wire)."""
    _name = 'vineyard.observation'
    _description = 'Observation'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(string='Title', required=True, tracking=True)
    active = fields.Boolean(default=True)
    vineyard_id = fields.Many2one(
        'vineyard.vineyard', string='Vineyard', required=True, ondelete='restrict', index=True, tracking=True,
        compute='_compute_vineyard_id', store=True, readonly=False, precompute=True)
    block_id = fields.Many2one(
        'vineyard.block', string='Block', ondelete='restrict', index=True, tracking=True,
        domain="[('vineyard_id', '=?', vineyard_id)]", help='Leave empty when it concerns the whole vineyard.')
    company_id = fields.Many2one(related='vineyard_id.company_id', store=True, index=True)
    user_id = fields.Many2one(
        'res.users', string='Observed By', default=lambda self: self.env.user, tracking=True, index=True,
        domain=[('share', '=', False)])
    date = fields.Datetime(string='Observed At', required=True, default=fields.Datetime.now, tracking=True)
    type_id = fields.Many2one('vineyard.observation.type', string='Type', ondelete='restrict', tracking=True)
    severity_id = fields.Many2one('vineyard.severity', string='Severity', ondelete='restrict', tracking=True)
    severity_color = fields.Integer(related='severity_id.color')
    description = fields.Html()
    photo_ids = fields.One2many('vineyard.photo', 'observation_id', string='Photos')

    @api.depends('block_id')
    def _compute_vineyard_id(self):
        for observation in self:
            observation.vineyard_id = observation.block_id.vineyard_id or observation.vineyard_id

    @api.onchange('vineyard_id')
    def _onchange_vineyard_id(self):
        if self.block_id.vineyard_id != self.vineyard_id:
            self.block_id = False
