from odoo import api, fields, models


class EmEvent(models.Model):
    _inherit = 'em.event'

    work_type_ids = fields.Many2many(
        'advanced.timesheet.work.type', 'em_event_work_type_rel', 'event_id', 'work_type_id', string='Work Types',
        help='People pick one of these in their timesheet to book time on this event.')
    em_hours_worked = fields.Float('Hours Worked', compute='_compute_em_hours_worked', compute_sudo=True,
                                   help='By everyone together, whatever the status of their timesheet.')

    def _em_timesheet_domain(self):
        """The timesheet lines of the event. A Work Type of several events (e.g.
        a repeating market) only counts on the event's own days."""
        self.ensure_one()
        event = self.sudo().with_context(active_test=False)
        shared = event.work_type_ids.filtered(lambda t: len(t.em_event_ids) > 1)
        days = event._em_days()
        return [
            ('company_id', '=', event.company_id.id), ('work_type_id', 'in', event.work_type_ids.ids),
            '|', ('work_type_id', 'not in', shared.ids),
            '&', ('date', '>=', days[0]), ('date', '<=', days[-1]),
        ]

    @api.depends('work_type_ids', 'date_start', 'date_end', 'tz', 'company_id')
    def _compute_em_hours_worked(self):
        # Only the total: whose hours they are stays in Timesheets.
        Line = self.env['advanced.timesheet.line']
        for event in self:
            event.em_hours_worked = Line._read_group(
                event._em_timesheet_domain(), [], ['unit_amount:sum'])[0][0] or 0.0 if event.work_type_ids and event.id else 0.0

    def action_em_create_work_type(self):
        self.ensure_one()
        self.check_access('write')
        # sudo: a Work Type for the event is part of planning it, which the user may do.
        work_type = self.env['advanced.timesheet.work.type'].sudo().create({'name': self.display_name})
        self.work_type_ids = [fields.Command.link(work_type.id)]

    def action_view_em_timesheet_lines(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': self.env._('Hours Worked'), 'res_model': 'advanced.timesheet.line',
            'view_mode': 'list,form', 'domain': self._em_timesheet_domain(), 'context': {'create': False},
        }

    def _em_series_values(self):
        return {**super()._em_series_values(), 'work_type_ids': [fields.Command.set(self.work_type_ids.ids)]}
