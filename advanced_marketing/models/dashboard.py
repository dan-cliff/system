from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

DAYS = 30


class AdvancedMarketingDashboard(models.AbstractModel):
    _name = 'advanced.marketing.dashboard'
    _description = 'Marketing Dashboard'

    @api.model
    def get_data(self):
        """Everything the dashboard shows, limited to what the user may see."""
        if not self.env.user.has_group('advanced_marketing.group_am_user'):
            raise AccessError(_("You need access to Marketing Manager."))
        Mailing = self.env['advanced.marketing.mailing']
        Trace = self.env['advanced.marketing.trace']
        since = fields.Datetime.now() - timedelta(days=DAYS)
        period = [('is_test', '=', False), ('sent_date', '>=', since)]
        totals = {}
        for channel, sent, opened, clicked, bounced, unsubscribed in Trace._read_group(
                period, ['channel'], ['__count', 'open_date:count', 'click_date:count', 'bounce_date:count',
                                      'unsubscribe_date:count']):
            totals[channel] = {'sent': sent, 'opened': opened, 'clicked': clicked, 'bounced': bounced,
                               'unsubscribed': unsubscribed}
        email, sms = (totals.get(c, dict.fromkeys(('sent', 'opened', 'clicked', 'bounced', 'unsubscribed'), 0))
                      for c in ('email', 'sms'))
        sent = email['sent'] + sms['sent']

        def rate(value, total):
            return round(100.0 * value / total, 1) if total else 0

        today = fields.Date.context_today(self)
        days = [today - timedelta(days=offset) for offset in range(DAYS - 1, -1, -1)]
        series = {'email': dict.fromkeys(days, 0), 'sms': dict.fromkeys(days, 0)}
        for day, channel, count in Trace._read_group(period, ['sent_date:day', 'channel'], ['__count']):
            if day and day.date() in series[channel]:
                series[channel][day.date()] = count

        def row(mailing):
            date = mailing.sent_date or mailing.schedule_date
            return {
                'id': mailing.id, 'name': mailing.subject, 'channel': mailing.channel,
                'date': fields.Datetime.context_timestamp(self, date).strftime('%d/%m/%Y %H:%M') if date else '',
                'sent': mailing.sent_count, 'open_rate': mailing.open_rate, 'click_rate': mailing.click_rate,
            }

        own = [('automation_step_id', '=', False)]
        recent = Mailing.search(own + [('state', '=', 'sent')], order='sent_date desc', limit=6)
        upcoming = Mailing.search(own + [('state', 'in', ('scheduled', 'sending'))], order='schedule_date', limit=6)
        automations = self.env['advanced.marketing.automation'].search([('state', '=', 'running')], limit=6)
        return {
            'kpis': {
                'sent': sent, 'emails': email['sent'], 'texts': sms['sent'],
                'open_rate': rate(email['opened'], email['sent']),
                'click_rate': rate(email['clicked'] + sms['clicked'], sent),
                'bounce_rate': rate(email['bounced'] + sms['bounced'], sent),
                'unsubscribe_rate': rate(email['unsubscribed'] + sms['unsubscribed'], sent),
                'contacts': self.env['advanced.marketing.contact'].search_count([]),
                'drafts': Mailing.search_count(own + [('state', '=', 'draft')]),
            },
            'engines': {'email': Mailing._email_engine(), 'sms': Mailing._sms_engine(self.env.company)},
            'chart': {
                'labels': [day.strftime('%d/%m/%Y') for day in days],
                'email': list(series['email'].values()), 'sms': list(series['sms'].values()),
            },
            'recent': [row(m) for m in recent],
            'upcoming': [row(m) for m in upcoming],
            'automations': [{
                'id': a.id, 'name': a.name, 'participants': a.participant_count, 'running': a.running_count,
                'sent': a.sent_count, 'open_rate': a.open_rate} for a in automations],
            'can_create_mailing': Mailing.has_access('create'),
            'can_create_automation': self.env['advanced.marketing.automation'].has_access('create'),
        }
