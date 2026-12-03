# -*- coding: utf-8 -*-
from odoo import api, fields, models

from .hazard_report import PRIORITIES

# Technical workflow state, the same values as the Actions app's actions, so
# hazards count open actions the same way with or without it.
ACTION_STATES = [('open', 'Open'), ('in_progress', 'In Progress'), ('done', 'Done'), ('cancelled', 'Cancelled')]


class HazardAction(models.Model):
    """A corrective action for a hazard, used while the Actions app isn't
    installed. With Actions installed (advanced_actions_hazard), these are
    moved to advanced.action and Hazards raises its actions there."""
    _name = 'hazard.action'
    _description = 'Hazard Action'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'priority desc, date_deadline, id desc'

    name = fields.Char(string='Title', required=True, tracking=True)
    description = fields.Html()
    active = fields.Boolean(default=True)
    hazard_id = fields.Many2one(
        'hazard.report', string='Hazard', required=True, ondelete='cascade', index=True, tracking=True)
    control_type_id = fields.Many2one(
        'hazard.control.type', string='Control Type', ondelete='restrict', tracking=True,
        help='Hierarchy of Controls: how this action controls the hazard.')
    user_id = fields.Many2one(
        'res.users', string='Assigned To', tracking=True, index=True, domain=[('share', '=', False)],
        default=lambda self: self.env.user)
    date_deadline = fields.Date(string='Due Date', tracking=True, index=True)
    state = fields.Selection(
        ACTION_STATES, string='Status', default='open', required=True, tracking=True, copy=False, index=True)
    priority = fields.Selection(PRIORITIES, default='0')
    date_done = fields.Datetime(string='Completed At', readonly=True, copy=False)
    completion_notes = fields.Text(string='Completion Notes')
    company_id = fields.Many2one(related='hazard_id.company_id', store=True, string='Company')
    is_overdue = fields.Boolean(compute='_compute_is_overdue', search='_search_is_overdue', string='Overdue')

    @api.depends('date_deadline', 'state')
    def _compute_is_overdue(self):
        today = fields.Date.context_today(self)
        for action in self:
            action.is_overdue = bool(action.state in ('open', 'in_progress') and action.date_deadline
                                     and action.date_deadline < today)

    def _search_is_overdue(self, operator, value):
        if operator not in ('=', '!=') or not isinstance(value, bool):
            return NotImplemented
        domain = [('state', 'in', ('open', 'in_progress')),
                  ('date_deadline', '<', fields.Date.context_today(self))]
        return domain if (operator == '=') == value else ['!', '&', *domain]

    def action_start(self):
        self.filtered(lambda a: a.state == 'open').write({'state': 'in_progress'})
        return True

    def action_done(self):
        self.filtered(lambda a: a.state in ('open', 'in_progress')).write(
            {'state': 'done', 'date_done': fields.Datetime.now()})
        return True

    def action_cancel(self):
        self.filtered(lambda a: a.state in ('open', 'in_progress')).write({'state': 'cancelled'})
        return True

    def action_reopen(self):
        self.write({'state': 'open', 'date_done': False})
        return True
