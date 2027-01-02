from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

COMPLETE_GROUP = 'vineyard_management.group_harvest_complete'


class VineyardHarvest(models.Model):
    """The picking of a block for one vintage."""
    _name = 'vineyard.harvest'
    _description = 'Harvest'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_planned desc, id desc'

    name = fields.Char(string='Reference', readonly=True, copy=False, index=True, default='/')
    active = fields.Boolean(default=True)
    state = fields.Selection(
        [('planned', 'Planned'), ('in_progress', 'Picking'), ('done', 'Done'), ('cancelled', 'Cancelled')],
        string='Status', default='planned', required=True, tracking=True, copy=False, index=True)
    block_id = fields.Many2one(
        'vineyard.block', string='Block', required=True, ondelete='restrict', index=True, tracking=True)
    vineyard_id = fields.Many2one(related='block_id.vineyard_id', store=True, index=True)
    variety_id = fields.Many2one(
        'vineyard.variety', string='Variety', ondelete='restrict', index=True,
        compute='_compute_variety_id', store=True, readonly=False, precompute=True)
    company_id = fields.Many2one(related='block_id.company_id', store=True, index=True)
    responsible_person_id = fields.Many2one(
        'res.users', string='Responsible Person', default=lambda self: self.env.user, tracking=True, index=True,
        domain=[('share', '=', False)])
    vintage = fields.Date(
        compute='_compute_vintage', store=True, readonly=False, precompute=True, required=True, index=True,
        tracking=True)
    date_planned = fields.Date(
        string='Planned For', required=True, default=fields.Date.context_today, tracking=True, copy=False)
    date_done = fields.Datetime(string='Completed At', readonly=True, copy=False)
    method_id = fields.Many2one('vineyard.harvest.method', string='Method', ondelete='restrict', tracking=True)
    estimated_weight = fields.Float(string='Estimated (t)', digits=(12, 2), tracking=True)
    pick_ids = fields.One2many('vineyard.harvest.pick', 'harvest_id', string='Picks')
    net_weight = fields.Float(
        string='Picked (kg)', digits=(12, 1), compute='_compute_weights', store=True)
    yield_per_ha = fields.Float(
        string='Yield (t/ha)', digits=(12, 2), compute='_compute_weights', store=True, aggregator='avg')
    notes = fields.Html()

    @api.depends('block_id')
    def _compute_variety_id(self):
        for harvest in self:
            harvest.variety_id = harvest.block_id.variety_id

    @api.depends('date_planned', 'block_id')
    def _compute_vintage(self):
        for harvest in self:
            harvest.vintage = (harvest.company_id or self.env.company)._vineyard_vintage(harvest.date_planned)

    @api.depends('pick_ids.net_weight', 'block_id.area')
    def _compute_weights(self):
        for harvest in self:
            harvest.net_weight = sum(harvest.pick_ids.mapped('net_weight'))
            area = harvest.block_id.area
            harvest.yield_per_ha = harvest.net_weight / 1000 / area if area else 0

    @api.depends('name', 'block_id')
    def _compute_display_name(self):
        for harvest in self:
            harvest.display_name = f'{harvest.name} {harvest.block_id.sudo().display_name or ""}'.strip()

    def _normalise_vintage(self, vals):
        if vals.get('vintage'):
            vals['vintage'] = fields.Date.to_date(vals['vintage']).replace(month=1, day=1)
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._normalise_vintage(vals)
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('vineyard.harvest') or '/'
        return super().create(vals_list)

    def write(self, vals):
        return super().write(self._normalise_vintage(dict(vals)))

    def _check_complete_permission(self):
        if not self.env.user.has_group(COMPLETE_GROUP):
            raise AccessError(self.env._(
                'Only users with the "Harvests: Complete" permission can complete, cancel or reopen harvests.'))
        # The action writes with sudo(): the user must be able to see the harvest.
        self.check_access('read')

    def action_start(self):
        self.filtered(lambda h: h.state == 'planned').write({'state': 'in_progress'})

    def action_complete(self):
        self._check_complete_permission()
        for harvest in self.sudo().filtered(lambda h: h.state in ('planned', 'in_progress')):
            if not harvest.pick_ids:
                raise UserError(self.env._('Add the picks of %s before completing it.', harvest.name))
            harvest.write({'state': 'done', 'date_done': fields.Datetime.now()})
            if harvest.block_id.state in ('planned', 'planted'):
                harvest.block_id.state = 'producing'

    def action_cancel(self):
        self._check_complete_permission()
        self.sudo().write({'state': 'cancelled'})

    def action_reopen(self):
        self._check_complete_permission()
        for harvest in self.sudo():
            harvest.write({'state': 'in_progress' if harvest.pick_ids else 'planned', 'date_done': False})


class VineyardHarvestPick(models.Model):
    """A weighed load of grapes. Every pick is its own lot, so wine can be traced back to it."""
    _name = 'vineyard.harvest.pick'
    _description = 'Harvest Pick'
    _order = 'date, id'

    name = fields.Char(string='Pick', readonly=True, copy=False, index=True, default='/')
    harvest_id = fields.Many2one('vineyard.harvest', string='Harvest', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='harvest_id.company_id', store=True, index=True)
    block_id = fields.Many2one(related='harvest_id.block_id', store=True, index=True)
    variety_id = fields.Many2one(related='harvest_id.variety_id', store=True)
    vintage = fields.Date(related='harvest_id.vintage', store=True)
    harvest_state = fields.Selection(related='harvest_id.state', string='Harvest Status')
    date = fields.Datetime(string='Picked At', required=True, default=fields.Datetime.now)
    bin_count = fields.Integer(string='Bins')
    gross_weight = fields.Float(string='Gross (kg)', digits=(12, 1), required=True)
    tare_weight = fields.Float(string='Bins Empty (kg)', digits=(12, 1), help='Total weight of the empty bins.')
    net_weight = fields.Float(string='Net (kg)', digits=(12, 1), compute='_compute_net_weight', store=True)
    grade_id = fields.Many2one('vineyard.grape.grade', string='Grade', ondelete='restrict')
    baume = fields.Float(string='Sugar (°Baumé)', digits=(5, 1), aggregator='avg')
    temperature = fields.Float(string='Fruit Temperature (°C)', digits=(4, 1), aggregator='avg')
    rows = fields.Char()
    notes = fields.Char()

    @api.depends('gross_weight', 'tare_weight')
    def _compute_net_weight(self):
        for pick in self:
            pick.net_weight = pick.gross_weight - pick.tare_weight

    @api.depends('name', 'variety_id', 'net_weight')
    def _compute_display_name(self):
        for pick in self:
            variety = pick.variety_id.name
            pick.display_name = f'{pick.name} {variety} ({pick.net_weight:g} kg)' if variety else pick.name

    @api.constrains('gross_weight', 'tare_weight')
    def _check_weights(self):
        for pick in self:
            if pick.tare_weight < 0 or pick.net_weight <= 0:
                raise ValidationError(self.env._(
                    'The gross weight of a pick must be more than the weight of its empty bins.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            harvest = self.env['vineyard.harvest'].browse(vals.get('harvest_id')).sudo()
            if vals.get('name', '/') == '/' and harvest:
                # e.g. 27-HV-B1-0001: vintage, vineyard, block and a running number.
                number = self.env['ir.sequence'].next_by_code('vineyard.harvest.pick') or '/'
                vals['name'] = '-'.join(
                    [f'{harvest.vintage:%y}', harvest.vineyard_id.code, harvest.block_id.code, number])
        picks = super().create(vals_list)
        picks._check_harvest_open()
        return picks

    def write(self, vals):
        if set(vals) & {'gross_weight', 'tare_weight', 'harvest_id', 'date'}:
            self._check_harvest_open()
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_harvest_done(self):
        self._check_harvest_open()

    def _check_harvest_open(self):
        for pick in self:
            if pick.harvest_id.sudo().state in ('done', 'cancelled'):
                raise UserError(self.env._(
                    '%s is completed or cancelled. Reopen it to change its picks.', pick.harvest_id.sudo().name))
