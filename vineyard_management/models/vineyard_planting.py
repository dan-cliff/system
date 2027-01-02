from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class VineyardPlanting(models.Model):
    """Vines planted in, replanted in, or lost from a block."""
    _name = 'vineyard.planting'
    _description = 'Planting'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(string='Reference', readonly=True, copy=False, index=True, default='/')
    active = fields.Boolean(default=True)
    state = fields.Selection(
        [('planned', 'Planned'), ('done', 'Done'), ('cancelled', 'Cancelled')],
        string='Status', default='planned', required=True, tracking=True, copy=False, index=True)
    block_id = fields.Many2one(
        'vineyard.block', string='Block', required=True, ondelete='restrict', index=True, tracking=True)
    vineyard_id = fields.Many2one(related='block_id.vineyard_id', store=True, index=True)
    company_id = fields.Many2one(related='block_id.company_id', store=True, index=True)
    responsible_person_id = fields.Many2one(
        'res.users', string='Responsible Person', default=lambda self: self.env.user, tracking=True, index=True,
        domain=[('share', '=', False)])
    type_id = fields.Many2one(
        'vineyard.planting.type', string='Type', required=True, ondelete='restrict', tracking=True,
        default=lambda self: self.env['vineyard.planting.type'].search([], limit=1))
    effect = fields.Selection(related='type_id.effect')
    date = fields.Date(required=True, default=fields.Date.context_today, tracking=True)
    quantity = fields.Integer(string='Number of Vines', required=True, tracking=True)
    variety_id = fields.Many2one(
        'vineyard.variety', string='Variety', ondelete='restrict',
        compute='_compute_from_block', store=True, readonly=False, precompute=True)
    clone_id = fields.Many2one(
        'vineyard.clone', string='Clone', ondelete='restrict',
        compute='_compute_from_block', store=True, readonly=False, precompute=True,
        domain="['|', ('variety_id', '=', False), ('variety_id', '=', variety_id)]")
    rootstock_id = fields.Many2one(
        'vineyard.rootstock', string='Rootstock', ondelete='restrict',
        compute='_compute_from_block', store=True, readonly=False, precompute=True)
    supplier_id = fields.Many2one('res.partner', string='Nursery', help='Who supplied the vines.')
    supplier_batch = fields.Char(string='Nursery Batch', help='The nursery\'s batch or certification number.')
    rows = fields.Char(help='The rows this covers, e.g. "1 to 12".')
    reason = fields.Char(help='Why the vines were lost or removed.')
    notes = fields.Html()

    _quantity_positive = models.Constraint('CHECK(quantity > 0)', 'The number of vines must be more than zero.')

    @api.depends('block_id')
    def _compute_from_block(self):
        for planting in self:
            block = planting.block_id
            planting.variety_id = block.variety_id
            planting.clone_id = block.clone_id
            planting.rootstock_id = block.rootstock_id

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('vineyard.planting') or '/'
        return super().create(vals_list)

    @api.constrains('state', 'quantity', 'type_id', 'block_id')
    def _check_vine_count(self):
        for block in self.block_id.sudo():
            if block.vine_count < 0:
                raise ValidationError(self.env._(
                    '"%s" would have fewer than zero vines. Check the vines planted and lost.', block.display_name))

    def action_done(self):
        for planting in self.filtered(lambda p: p.state == 'planned'):
            if planting.date > fields.Date.context_today(planting):
                raise UserError(self.env._(
                    '%s is planned for a future date. Set the date it was done first.', planting.name))
            planting.state = 'done'
            if planting.effect == 'add':
                # The block takes on what was planted in it, unless it already says.
                block = planting.block_id.sudo()
                vals = {name: planting[name].id for name in ('variety_id', 'clone_id', 'rootstock_id')
                        if planting[name] and not block[name]}
                if block.state == 'planned':
                    vals['state'] = 'planted'
                if vals:
                    block.write(vals)

    def action_cancel(self):
        self.write({'state': 'cancelled'})

    def action_reset(self):
        self.write({'state': 'planned'})
