from odoo import fields, models


class EmEvent(models.Model):
    _inherit = 'em.event'

    duty_ids = fields.Many2many('rostering.duty', 'em_event_rostering_duty_rel', 'event_id', 'duty_id', string='Duties',
                                check_company=True, help='The jobs to be done at the event.')
    em_shift_ids = fields.One2many('rostering.shift', 'em_event_id', string='Shifts',
                                   groups='advanced_rostering.group_rostering_user')
    em_shift_count = fields.Integer('Shift Count', compute='_compute_em_shift_count')
    em_open_shift_count = fields.Integer('Unfilled Shifts', compute='_compute_em_shift_count')

    def _compute_em_shift_count(self):
        self._em_link_count('rostering.shift', 'em_shift_count')
        self._em_link_count('rostering.shift', 'em_open_shift_count', [('is_assigned', '=', False)])

    def action_em_create_duty(self):
        self.ensure_one()
        self.check_access('write')
        # sudo: a duty for the event is part of planning it, which the user may do.
        duty = self.env['rostering.duty'].sudo().create({'name': self.name, 'company_id': self.company_id.id})
        self.duty_ids = [fields.Command.link(duty.id)]

    def action_em_add_shifts(self):
        self.ensure_one()
        start, end = self._em_local(self.date_start), self._em_local(self.date_end)
        start_time, end_time = start.hour + start.minute / 60, end.hour + end.minute / 60
        if end_time <= start_time:
            end_time = min(start_time + 8, 23.75)
        return {
            'type': 'ir.actions.act_window', 'name': self.env._('Add Shifts'), 'res_model': 'em.shift.wizard',
            'view_mode': 'form', 'target': 'new',
            'context': {
                'default_event_id': self.id, 'default_date_from': fields.Date.to_string(start.date()),
                'default_date_to': fields.Date.to_string(end.date()), 'default_start_time': start_time,
                'default_end_time': end_time,
                'default_duty_id': self.duty_ids.id if len(self.duty_ids) == 1 else False,
            },
        }

    def action_view_em_shifts(self):
        action = self._em_link_action('rostering.shift', self.env._('Shifts'), 'advanced_rostering.action_rostering_shift')
        action['context'] = {'default_em_event_id': self.id, 'initial_date': fields.Date.to_string(self._em_days()[0])}
        return action

    def _em_series_values(self):
        return {**super()._em_series_values(), 'duty_ids': [fields.Command.set(self.duty_ids.ids)]}
