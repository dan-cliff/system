from datetime import datetime, timedelta

from dateutil.relativedelta import relativedelta
from dateutil.rrule import DAILY, MONTHLY, WEEKLY, YEARLY, rrule

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

WEEKDAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']
# Fixed lists: the dates are worked out from these values (CLAUDE.md > Choice fields).
FREQUENCIES = [('daily', 'Days'), ('weekly', 'Weeks'), ('monthly', 'Months'), ('yearly', 'Years')]
RRULE_FREQUENCIES = {'daily': DAILY, 'weekly': WEEKLY, 'monthly': MONTHLY, 'yearly': YEARLY}
# Never make more events than this in one go.
MAX_EVENTS = 400


class EmEventSeries(models.Model):
    """An event that repeats. Each occurrence is an event of its own, copied
    from the template event, so it has its own registrations, roster and so on.
    A series without an end is kept filled a number of months ahead (Settings)
    by a daily job."""
    _name = 'em.event.series'
    _description = 'Repeating Event'
    _rec_name = 'summary'

    template_event_id = fields.Many2one(
        'em.event', string='Copied From', required=True, readonly=True, ondelete='cascade', index=True,
        help='New occurrences are copied from this event.')
    company_id = fields.Many2one(related='template_event_id.company_id', store=True)
    event_ids = fields.One2many('em.event', 'series_id', string='Events')
    event_count = fields.Integer('Events Made', compute='_compute_event_count')
    date_start = fields.Date('First Date', required=True, readonly=True)
    interval = fields.Integer('Repeat Every', default=1, required=True)
    frequency = fields.Selection(FREQUENCIES, string='Unit', default='weekly', required=True)
    mon = fields.Boolean('Monday')
    tue = fields.Boolean('Tuesday')
    wed = fields.Boolean('Wednesday')
    thu = fields.Boolean('Thursday')
    fri = fields.Boolean('Friday')
    sat = fields.Boolean('Saturday')
    sun = fields.Boolean('Sunday')
    month_by = fields.Selection(
        [('date', 'On the same date'), ('weekday', 'On the same weekday (e.g. the 2nd Sunday)')],
        string='Each Month', default='weekday', required=True)
    end_type = fields.Selection(
        [('forever', 'Never'), ('count', 'After a number of events'), ('until', 'On a date')],
        string='Ends', default='until', required=True)
    count = fields.Integer('Number of Events', default=10, help='Including the first one.')
    until = fields.Date('Last Date')
    generated_until = fields.Date(
        'Made Until', readonly=True, copy=False,
        help='Occurrences up to this date have been made. Ones deleted since are not made again.')
    summary = fields.Char('Repeats', compute='_compute_summary')

    _interval_positive = models.Constraint('CHECK (interval > 0)', 'Repeat every 1 or more.')

    @api.model
    def _em_weekday_field(self, day):
        return WEEKDAYS[day.weekday()]

    def _compute_event_count(self):
        counts = dict(self.env['em.event']._read_group([('series_id', 'in', self.ids)], ['series_id'], ['__count']))
        for series in self:
            series.event_count = counts.get(series, 0)

    @api.depends('interval', 'frequency', 'month_by', 'end_type', 'count', 'until', 'date_start', *WEEKDAYS)
    def _compute_summary(self):
        units = {'daily': self.env._('day'), 'weekly': self.env._('week'), 'monthly': self.env._('month'),
                 'yearly': self.env._('year')}
        plurals = dict(self._fields['frequency']._description_selection(self.env))
        for series in self:
            if not series.frequency:
                series.summary = False
                continue
            text = (self.env._('Every %s', units[series.frequency]) if series.interval == 1 else
                    self.env._('Every %(count)s %(unit)s', count=series.interval,
                               unit=plurals[series.frequency].lower()))
            if series.frequency == 'weekly':
                days = [series._fields[name]._description_string(self.env) for name in WEEKDAYS if series[name]]
                if days:
                    text = self.env._('%(rule)s on %(days)s', rule=text, days=', '.join(days))
            if series.end_type == 'until' and series.until:
                text = self.env._('%(rule)s until %(date)s', rule=text, date=series.until.strftime('%d/%m/%Y'))
            elif series.end_type == 'count':
                text = self.env._('%(rule)s, %(count)s times', rule=text, count=series.count)
            series.summary = text

    @api.constrains('frequency', 'date_start', 'end_type', 'count', 'until', *WEEKDAYS)
    def _check_rule(self):
        for series in self:
            if series.frequency == 'weekly' and not series[self._em_weekday_field(series.date_start)]:
                raise ValidationError(self.env._(
                    'The first event is on a %s: tick that day too.',
                    series._fields[self._em_weekday_field(series.date_start)]._description_string(self.env)))
            if series.end_type == 'count' and not 1 < series.count <= MAX_EVENTS:
                raise ValidationError(self.env._('Repeat between 2 and %s times.', MAX_EVENTS))
            if series.end_type == 'until' and (not series.until or series.until < series.date_start):
                raise ValidationError(self.env._('Give the last date, after the first event.'))

    # ------------------------------------------------------------------
    # Occurrences
    # ------------------------------------------------------------------
    @api.model
    def _em_horizon(self):
        months = int(self.env['ir.config_parameter'].sudo().get_param('event_management.series_months') or 6)
        return fields.Date.context_today(self) + relativedelta(months=max(months, 1))

    def _em_dates(self):
        """Every date of the rule, up to its end or the horizon."""
        self.ensure_one()
        start = self.date_start
        rule = {'dtstart': datetime.combine(start, datetime.min.time()), 'interval': self.interval}
        if self.frequency == 'weekly':
            rule['byweekday'] = [index for index, name in enumerate(WEEKDAYS) if self[name]]
        elif self.frequency == 'monthly' and self.month_by == 'weekday':
            nth = (start.day - 1) // 7 + 1
            rule.update(byweekday=start.weekday(), bysetpos=nth if nth < 5 else -1)
        elif self.frequency == 'monthly' and start.day > 28:
            # The 31st becomes the last day of shorter months.
            rule.update(bymonthday=list(range(28, start.day + 1)), bysetpos=-1)
        if self.end_type == 'count':
            rule['count'] = self.count
        else:
            last = self.until if self.end_type == 'until' else max(self._em_horizon(), start)
            rule['until'] = datetime.combine(last, datetime.max.time())
        dates = []
        for value in rrule(RRULE_FREQUENCIES[self.frequency], **rule):
            dates.append(value.date())
            if len(dates) > MAX_EVENTS and self.end_type != 'forever':
                raise UserError(self.env._('This makes more than %s events. Pick an earlier end.', MAX_EVENTS))
        return dates

    def _em_occurrence_values(self, day):
        """Values that turn a copy of the template event into the one on ``day``."""
        self.ensure_one()
        template = self.template_event_id
        days = (day - template._em_local(template.date_start).date()).days
        return {
            'name': template.name,
            'series_id': self.id,
            'state': template.state if template.state in ('draft', 'confirmed') else 'confirmed',
            'is_published': template.is_published,
            **{name: template._em_shift(template[name], days) for name in (
                'date_start', 'date_end', 'registration_start', 'registration_end', 'vendor_registration_end')},
        }

    def _em_shift_options(self, event, day):
        """Move the dates of the copied tickets and accommodation along."""
        template = self.template_event_id
        days = (day - template._em_local(template.date_start).date()).days
        for ticket in event.ticket_ids.filtered('sale_end'):
            ticket.sale_end = event._em_shift(ticket.sale_end, days)
        for stay in event.accommodation_ids.filtered(lambda s: s.date_from or s.date_to):
            stay.write({name: stay[name] and stay[name] + timedelta(days=days) for name in ('date_from', 'date_to')})

    def _em_generate(self):
        """Make the occurrences that are due, once each."""
        made = self.env['em.event']
        for series in self:
            after = series.generated_until or series.date_start
            dates = [day for day in series._em_dates() if day > after]
            if not dates:
                continue
            dates = dates[:MAX_EVENTS]
            for day in dates:
                event = series.template_event_id.with_context(mail_create_nosubscribe=True).copy(
                    series._em_occurrence_values(day))
                series._em_shift_options(event, day)
                made |= event
            series.generated_until = dates[-1]
        return made

    def action_generate(self):
        self.ensure_one()
        self.template_event_id.check_access('write')
        self.template_event_id.series_id = self
        self._em_generate()
        return self.template_event_id.action_view_series()

    @api.model
    def _cron_generate(self):
        for series in self.search([('end_type', '=', 'forever'), ('template_event_id.state', '!=', 'cancelled')]):
            series._em_generate()

    def action_stop(self):
        """Stop repeating: delete the coming events nobody registered for."""
        self.ensure_one()
        self.check_access('write')
        now = fields.Datetime.now()
        coming = self.event_ids.filtered(lambda e: e.date_start > now and e != self.template_event_id
                                         and not e.sudo().registration_ids)
        template = self.template_event_id
        today = max(fields.Date.context_today(self), self.date_start)
        # sudo: part of changing the series, which the user may do.
        coming.sudo().unlink()
        self.write({'end_type': 'until', 'until': today, 'generated_until': today})
        return {
            'type': 'ir.actions.act_window', 'res_model': 'em.event', 'res_id': template.id,
            'view_mode': 'form', 'views': [(False, 'form')], 'target': 'current',
        }

    @api.model
    def _em_before_event_unlink(self, events):
        """Series copied from an event being deleted go on with another of theirs."""
        for series in self.search([('template_event_id', 'in', events.ids)]):
            others = (series.event_ids - events).sorted('date_start', reverse=True)
            if others:
                series.template_event_id = others[0]

    # ------------------------------------------------------------------
    # Changing the following events
    # ------------------------------------------------------------------
    def _em_apply_to_following(self, event):
        """Copy this event's details to the later events of the series, and to
        those still to be made. Tickets, stalls and accommodation are only
        replaced on events without registrations."""
        self.ensure_one()
        event.check_access('write')
        following = self.event_ids.filtered(
            lambda e: e.date_start > event.date_start and e.state in ('draft', 'confirmed'))
        following.check_access('write')
        self.template_event_id = event
        kept = self.env['em.event']
        for other in following:
            day = other._em_local(other.date_start).date()
            values = self._em_occurrence_values(day)
            values.pop('state')
            values.update({name: event[name].id for name in ('type_id', 'user_id', 'venue_id', 'website_id')})
            values.update({name: event[name] for name in (
                'tz', 'summary', 'description', 'max_attendees', 'vendor_online_purchase', 'vendor_info',
                'help_email', 'help_url', 'image_1920')})
            replace = not other.sudo().registration_ids
            if replace:
                other.ticket_ids.unlink()
                other.stall_ids.unlink()
                other.accommodation_ids.unlink()
                for name in ('ticket_ids', 'stall_ids', 'accommodation_ids'):
                    values[name] = [fields.Command.create(vals) for vals in event[name].copy_data({'event_id': other.id})]
            else:
                kept |= other
            other.write(values)
            if replace:
                self._em_shift_options(other, day)
        message = self.env._('%s following events updated.', len(following))
        if kept:
            message += ' ' + self.env._(
                'These already have registrations, so their tickets, stalls and accommodation stayed as they '
                'were: %s.', ', '.join(kept.mapped('display_name')))
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'type': 'warning' if kept else 'success', 'message': message, 'sticky': bool(kept)},
        }
