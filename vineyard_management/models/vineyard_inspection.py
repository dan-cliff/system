from odoo import api, fields, models


class VineyardInspection(models.Model):
    """A planned or finished walk through a block, recording how the vines are going."""
    _name = 'vineyard.inspection'
    _description = 'Field Inspection'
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
    variety_id = fields.Many2one(related='block_id.variety_id', string='Variety')
    company_id = fields.Many2one(related='block_id.company_id', store=True, index=True)
    user_id = fields.Many2one(
        'res.users', string='Inspector', default=lambda self: self.env.user, tracking=True, index=True,
        domain=[('share', '=', False)])
    date = fields.Datetime(string='Inspected At', required=True, default=fields.Datetime.now, tracking=True)
    growth_stage_id = fields.Many2one(
        'vineyard.growth.stage', string='Growth Stage', ondelete='restrict', tracking=True)
    condition_id = fields.Many2one(
        'vineyard.vine.condition', string='Vine Condition', ondelete='restrict', tracking=True)
    rows = fields.Char(string='Rows Inspected', help='The rows that were checked, e.g. "3, 9 and 14".')
    estimated_yield = fields.Float(string='Estimated Yield (t)', digits=(12, 2), tracking=True)
    notes = fields.Html()
    finding_ids = fields.One2many('vineyard.inspection.finding', 'inspection_id', string='Findings', copy=False)
    finding_count = fields.Integer(string='Findings Recorded', compute='_compute_finding_count', store=True)
    photo_ids = fields.One2many('vineyard.photo', 'inspection_id', string='Photos')

    @api.depends('finding_ids')
    def _compute_finding_count(self):
        for inspection in self:
            inspection.finding_count = len(inspection.finding_ids)

    @api.depends('name', 'block_id')
    def _compute_display_name(self):
        for inspection in self:
            inspection.display_name = f'{inspection.name} {inspection.block_id.sudo().display_name or ""}'.strip()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('vineyard.inspection') or '/'
        return super().create(vals_list)

    def action_done(self):
        self.write({'state': 'done'})

    def action_cancel(self):
        self.write({'state': 'cancelled'})

    def action_reset(self):
        self.write({'state': 'planned'})


class VineyardInspectionFinding(models.Model):
    """A pest, disease or other problem seen on an inspection."""
    _name = 'vineyard.inspection.finding'
    _description = 'Inspection Finding'
    _order = 'inspection_id, id'
    _rec_name = 'issue_id'

    inspection_id = fields.Many2one(
        'vineyard.inspection', string='Inspection', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='inspection_id.company_id', store=True)
    block_id = fields.Many2one(related='inspection_id.block_id', store=True)
    issue_id = fields.Many2one('vineyard.issue', string='Issue', required=True, ondelete='restrict')
    issue_type_id = fields.Many2one(related='issue_id.type_id', store=True)
    severity_id = fields.Many2one('vineyard.severity', string='Severity', ondelete='restrict')
    severity_color = fields.Integer(related='severity_id.color')
    affected = fields.Float(string='Vines Affected (%)', digits=(5, 1))
    rows = fields.Char(help='Where it was seen, e.g. "Rows 4 to 6, southern end".')
    notes = fields.Text()

    _affected_percent = models.Constraint(
        'CHECK(affected >= 0 AND affected <= 100)', 'Vines Affected must be between 0 and 100%.')
