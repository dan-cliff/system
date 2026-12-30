from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class EmShiftWizard(models.TransientModel):
    """Adds the shifts an event needs, with the user's own Rostering rights."""
    _name = 'em.shift.wizard'
    _description = 'Add Event Shifts'

    event_id = fields.Many2one('em.event', string='Event', required=True)
    company_id = fields.Many2one(related='event_id.company_id')
    duty_id = fields.Many2one('rostering.duty', string='Duty', required=True,
                              domain="[('company_id', 'in', (company_id, False))]")
    date_from = fields.Date('From', required=True)
    date_to = fields.Date('To', required=True)
    start_time = fields.Float('Starts', required=True)
    end_time = fields.Float('Ends', required=True)
    quantity = fields.Integer('People Needed', default=1, required=True, help='On each day.')
    user_ids = fields.Many2many('res.users', string='People', domain="[('share', '=', False), ('company_ids', 'in', company_id)]",
                                help='Leave empty to add open shifts and fill them later in Rostering.')
    roster_id = fields.Many2one(
        'rostering.roster', string='Roster', domain="[('company_id', '=', company_id), ('state', '=', 'draft'), "
        "('date_start', '<=', date_to), ('date_end', '>=', date_from)]",
        help="Empty: the roster this event's shifts are already on, else the only draft roster of that period, "
             "else a new one named after the event.")

    @api.constrains('date_from', 'date_to', 'quantity')
    def _check_values(self):
        for wizard in self:
            if wizard.date_to < wizard.date_from:
                raise ValidationError(self.env._('The last day is before the first.'))
            if (wizard.date_to - wizard.date_from).days > 60:
                raise ValidationError(self.env._('Add shifts for at most 60 days at a time.'))
            if not 1 <= wizard.quantity <= 100:
                raise ValidationError(self.env._('Between 1 and 100 people can be needed.'))

    def _em_roster(self, day):
        self.ensure_one()
        Roster = self.env['rostering.roster']
        if self.roster_id and self.roster_id.date_start <= day <= self.roster_id.date_end:
            return self.roster_id
        rosters = Roster.search([
            ('company_id', '=', self.company_id.id), ('date_start', '<=', day), ('date_end', '>=', day)])
        used = rosters.filtered(lambda r: r.can_edit and self.event_id in r.shift_ids.em_event_id)
        if used:
            return used[0]
        drafts = rosters.filtered(lambda r: r.state == 'draft' and r.can_edit)
        if len(drafts) == 1:
            return drafts
        return Roster.create({'name': self.event_id.name, 'company_id': self.company_id.id, 'date_start': day})

    def action_add(self):
        self.ensure_one()
        if len(self.user_ids) > self.quantity:
            raise UserError(self.env._('You picked %(picked)s people but only %(needed)s are needed.',
                                       picked=len(self.user_ids), needed=self.quantity))
        people = self.user_ids.ids + [False] * (self.quantity - len(self.user_ids))
        for number in range((self.date_to - self.date_from).days + 1):
            day = self.date_from + timedelta(days=number)
            roster = self._em_roster(day)
            self.env['rostering.shift'].create([{
                'roster_id': roster.id, 'date': day, 'duty_id': self.duty_id.id, 'user_id': user_id,
                'start_time': self.start_time, 'end_time': self.end_time, 'em_event_id': self.event_id.id,
            } for user_id in people])
        event = self.event_id
        if self.duty_id not in event.duty_ids and event.has_access('write'):
            event.duty_ids = [fields.Command.link(self.duty_id.id)]
        return {'type': 'ir.actions.act_window_close'}
