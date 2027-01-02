# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import plaintext2html

# Workflow state: buttons, filters and access depend on these values
# (CLAUDE.md > Choice fields).
HAZARD_STATES = [
    ('reported', 'Reported'),
    ('assessed', 'Assessed'),
    ('controlling', 'Controls in Progress'),
    ('closed', 'Closed'),
    ('cancelled', 'Cancelled'),
]
# Odoo's star widget, the same values as the Actions app's priority.
PRIORITIES = [('0', 'Normal'), ('1', 'Important'), ('2', 'Very Important'), ('3', 'Critical')]
OPEN_ACTION_STATES = ('open', 'in_progress')
CLOSE_GROUP = 'hazard_management.group_hazard_close'


class HazardReport(models.Model):
    """A hazard someone spotted at work, its risk and the actions that control it."""
    _name = 'hazard.report'
    _description = 'Hazard'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_identified desc, id desc'
    _rec_names_search = ['name', 'reference']

    reference = fields.Char(string='Reference', readonly=True, copy=False, index=True, default='/')
    name = fields.Char(string='Title', required=True, tracking=True)
    active = fields.Boolean(default=True)
    state = fields.Selection(
        HAZARD_STATES, string='Status', default='reported', required=True, tracking=True, copy=False, index=True)
    description = fields.Html(help='What the hazard is, and how someone could be hurt.')
    category_id = fields.Many2one('hazard.category', string='Category', ondelete='restrict', tracking=True)
    location_description = fields.Char(
        string='Where', tracking=True, help='Where exactly the hazard is, e.g. "Workshop, beside the bench saw".')
    date_identified = fields.Datetime(
        string='Identified At', required=True, default=fields.Datetime.now, tracking=True)
    reported_by_id = fields.Many2one(
        'res.users', string='Reported By', default=lambda self: self.env.user, tracking=True,
        domain=[('share', '=', False)])
    user_id = fields.Many2one(
        'res.users', string='Responsible', tracking=True, index=True, domain=[('share', '=', False)],
        default=lambda self: self.env.company.hazard_default_user_id,
        help='Looks after the hazard until it is controlled. Gets the actions raised for it by default.')
    immediate_action = fields.Text(
        string='Immediate Action Taken', help='What was done straight away to make the area safe.')
    company_id = fields.Many2one(
        'res.company', string='Company', required=True, index=True, tracking=True,
        default=lambda self: self.env.company)

    # Risk before controls.
    likelihood_id = fields.Many2one('hazard.likelihood', string='Likelihood', ondelete='restrict', tracking=True)
    consequence_id = fields.Many2one('hazard.consequence', string='Consequence', ondelete='restrict', tracking=True)
    risk_score = fields.Integer(compute='_compute_risk', store=True, string='Risk Score')
    risk_level_id = fields.Many2one(
        'hazard.risk.level', compute='_compute_risk', store=True, string='Risk Level', index=True)
    risk_color = fields.Integer(related='risk_level_id.color', string='Risk Colour')
    # Risk once the controls are in place.
    residual_likelihood_id = fields.Many2one(
        'hazard.likelihood', string='Residual Likelihood', ondelete='restrict', tracking=True)
    residual_consequence_id = fields.Many2one(
        'hazard.consequence', string='Residual Consequence', ondelete='restrict', tracking=True)
    residual_risk_score = fields.Integer(compute='_compute_risk', store=True, string='Residual Risk Score')
    residual_risk_level_id = fields.Many2one(
        'hazard.risk.level', compute='_compute_risk', store=True, string='Residual Risk Level')
    residual_risk_color = fields.Integer(related='residual_risk_level_id.color', string='Residual Risk Colour')
    priority = fields.Selection(PRIORITIES, default='0', tracking=True)

    photo_ids = fields.One2many('hazard.photo', 'hazard_id', string='Photos')
    photo_count = fields.Integer(compute='_compute_photo_count')
    image_128 = fields.Image(compute='_compute_image', string='Photo')

    # The app's own actions. With the Actions app installed, the
    # advanced_actions_hazard bridge points this field at advanced.action.
    action_ids = fields.One2many('hazard.action', 'hazard_id', string='Actions')
    action_count = fields.Integer(compute='_compute_action_counts', string='Actions Raised')
    action_open_count = fields.Integer(compute='_compute_action_counts', string='Open Actions')
    date_closed = fields.Datetime(string='Closed At', readonly=True, copy=False, tracking=True)

    # ── Computes ─────────────────────────────────────────────────────────
    @api.depends('likelihood_id.score', 'consequence_id.score',
                 'residual_likelihood_id.score', 'residual_consequence_id.score')
    def _compute_risk(self):
        Level = self.env['hazard.risk.level']
        for hazard in self:
            score = (hazard.likelihood_id.score or 0) * (hazard.consequence_id.score or 0)
            residual = (hazard.residual_likelihood_id.score or 0) * (hazard.residual_consequence_id.score or 0)
            hazard.risk_score = score
            hazard.risk_level_id = Level._for_score(score)
            hazard.residual_risk_score = residual
            hazard.residual_risk_level_id = Level._for_score(residual)

    @api.depends('photo_ids')
    def _compute_photo_count(self):
        for hazard in self:
            hazard.photo_count = len(hazard.photo_ids)

    @api.depends('photo_ids.image_128')
    def _compute_image(self):
        for hazard in self:
            hazard.image_128 = hazard.photo_ids[:1].image_128

    @api.depends('action_ids.state')
    def _compute_action_counts(self):
        for hazard in self:
            hazard.action_count = len(hazard.action_ids)
            hazard.action_open_count = len(hazard.action_ids.filtered(lambda a: a.state in OPEN_ACTION_STATES))

    @api.depends('reference', 'name')
    def _compute_display_name(self):
        for hazard in self:
            if hazard.reference and hazard.reference != '/':
                hazard.display_name = f'{hazard.reference} {hazard.name or ""}'.strip()
            else:
                hazard.display_name = hazard.name

    # ── CRUD ─────────────────────────────────────────────────────────────
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('reference', '/') == '/':
                vals['reference'] = self.env['ir.sequence'].next_by_code('hazard.report') or '/'
        return super().create(vals_list)

    # ── Workflow ─────────────────────────────────────────────────────────
    def action_assess(self):
        for hazard in self:
            if not (hazard.likelihood_id and hazard.consequence_id):
                raise UserError(self.env._(
                    'Choose the Likelihood and Consequence of "%s" to assess its risk.', hazard.display_name))
        self.filtered(lambda h: h.state == 'reported').write({'state': 'assessed'})
        return True

    def action_start_controls(self):
        self.filtered(lambda h: h.state in ('reported', 'assessed')).write({'state': 'controlling'})
        return True

    def _check_close_permission(self):
        if not self.env.user.has_group(CLOSE_GROUP):
            raise AccessError(self.env._(
                'Only users with the "Hazards: Close" permission can close, cancel or reopen hazards.'))

    def action_close(self):
        self._check_close_permission()
        for hazard in self:
            if hazard.action_open_count:
                raise UserError(self.env._(
                    '"%(hazard)s" still has %(count)s open action(s). Complete or cancel them before '
                    'closing the hazard.', hazard=hazard.display_name, count=hazard.action_open_count))
        self.sudo().write({'state': 'closed', 'date_closed': fields.Datetime.now()})
        return True

    def action_cancel(self):
        self._check_close_permission()
        self.sudo().write({'state': 'cancelled'})
        return True

    def action_reopen(self):
        self._check_close_permission()
        self.sudo().write({'state': 'reported', 'date_closed': False})
        return True

    # ── Photos ───────────────────────────────────────────────────────────
    def action_upload_photos(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Upload Photos'),
            'res_model': 'hazard.photo.upload',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_hazard_id': self.id},
        }

    # ── Actions ──────────────────────────────────────────────────────────
    def _action_window_name(self):
        return self.env._('Actions')

    def action_open_actions(self):
        """The hazard's actions (the bridge to the Actions app overrides it)."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self._action_window_name(),
            'res_model': 'hazard.action',
            'view_mode': 'list,form',
            'domain': [('hazard_id', '=', self.id)],
            'context': {'default_hazard_id': self.id},
        }

    def _action_default_user(self):
        self.ensure_one()
        return self.user_id or self.company_id.hazard_default_user_id or self.env.user

    def _action_due_date(self, days=None):
        """Due date of an action raised now: ``days`` from today, or the risk level's response time."""
        self.ensure_one()
        if days is None:
            days = self.risk_level_id.action_days or 30
        return fields.Date.context_today(self) + timedelta(days=max(int(days or 0), 0))

    def _create_hazard_actions(self, recommendations):
        """Raise actions for this hazard from a list of dicts with keys ``name``,
        ``description`` (plain text), ``control_type_id``, ``priority`` ('0'-'3'),
        ``days`` (due in) and optionally ``user_id``. Returns the actions.

        Without the Actions app they are Hazards' own actions; the
        advanced_actions_hazard bridge overrides this to raise them in Actions."""
        self.ensure_one()
        vals_list = []
        for rec in recommendations:
            user = self.env['res.users'].browse(rec.get('user_id')) if rec.get('user_id') else \
                self._action_default_user()
            vals_list.append({
                'hazard_id': self.id,
                'name': rec['name'],
                'description': plaintext2html(rec.get('description') or ''),
                'control_type_id': rec.get('control_type_id') or False,
                'priority': rec.get('priority') or '0',
                'user_id': user.id,
                'date_deadline': self._action_due_date(rec.get('days')),
            })
        return self.env['hazard.action'].create(vals_list)
