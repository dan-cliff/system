"""Where Marketing Manager meets Odoo's email and SMS engines.

Emails go out as `mail.mail`, so the provider chosen in Settings (Postmark,
Twilio, MailChimp Transactional or the outgoing mail server) sends them. Texts
go out as `sms.sms`, so each company's SMS provider (Odoo or Twilio) sends them.
Nothing here talks to a provider itself: see CLAUDE.md > Email and SMS sending.
"""
from datetime import timedelta

from odoo import _, api, fields, models, tools

BOUNCES_BEFORE_BLOCK = 5


class MailMail(models.Model):
    _inherit = 'mail.mail'

    marketing_trace_ids = fields.One2many('advanced.marketing.trace', 'mail_id', string="Marketing Messages")
    is_marketing = fields.Boolean("Marketing Email", readonly=True)

    def _postprocess_sent_message(self, success_pids, success_emails, failure_reason=False, failure_type=None):
        # before super(): it deletes sent emails
        traces = self.filtered('is_marketing').sudo().marketing_trace_ids
        if traces:
            if failure_type:
                reason = failure_reason or self[:1].failure_reason or failure_type
                traces._mark('failed', error=str(reason)[:500])
            else:
                traces._mark('sent')
        return super()._postprocess_sent_message(
            success_pids, success_emails, failure_reason=failure_reason, failure_type=failure_type)


class MailThread(models.AbstractModel):
    _inherit = 'mail.thread'

    @api.model
    def _message_route_process(self, message, message_dict, routes):
        if routes:
            references = tools.mail.mail_header_msgid_re.findall(
                message_dict.get('references') or message_dict.get('in_reply_to') or '')
            if references:
                self.env['advanced.marketing.trace'].sudo().search(
                    [('message_id', 'in', references)])._mark('replied')
        return super()._message_route_process(message, message_dict, routes)

    @api.model
    def _routing_handle_bounce(self, email_message, message_dict):
        res = super()._routing_handle_bounce(email_message, message_dict)
        Trace = self.env['advanced.marketing.trace'].sudo()
        bounced_ids = message_dict.get('bounced_msg_ids')
        if bounced_ids:
            Trace.search([('message_id', 'in', bounced_ids)])._mark(
                'bounced', error=tools.html2plaintext(message_dict.get('body') or '')[:500])
        email = message_dict.get('bounced_email')
        if email:
            # stop writing to an address that keeps bouncing for more than a week
            since = fields.Datetime.now() - timedelta(weeks=13)
            dates = Trace.search([('email', '=', tools.email_normalize(email) or email),
                                  ('bounce_date', '>=', since)]).mapped('bounce_date')
            if len(dates) >= BOUNCES_BEFORE_BLOCK and max(dates) - min(dates) > timedelta(weeks=1):
                self.env['mail.blacklist'].sudo()._add(
                    email, message=_("Blocked automatically: marketing emails to this address keep bouncing."))
        return res


class SmsTracker(models.Model):
    _inherit = 'sms.tracker'

    marketing_trace_id = fields.Many2one('advanced.marketing.trace', ondelete='cascade', index='btree_not_null')

    def _lock_tracking_records(self):
        super()._lock_tracking_records()
        self._lock_records(self.marketing_trace_id)

    def _action_update_from_provider_error(self, provider_error):
        status, failure_type, reason = super()._action_update_from_provider_error(provider_error)
        self._marketing_failed(status == 'bounce', failure_type, reason)
        return status, failure_type, reason

    def _action_update_from_sms_state(self, sms_state, failure_type=False, failure_reason=False):
        super()._action_update_from_sms_state(sms_state, failure_type=failure_type, failure_reason=failure_reason)
        if sms_state in ('pending', 'sent'):
            self.marketing_trace_id._mark('sent')
        elif sms_state == 'error':
            self._marketing_failed(False, failure_type, failure_reason)
        elif sms_state == 'canceled':
            self.marketing_trace_id.filtered(lambda t: t.state in ('outgoing', 'processing')).write(
                {'state': 'cancelled', 'reason': 'cancelled'})

    def _marketing_failed(self, bounced, failure_type, reason):
        traces = self.marketing_trace_id
        if not traces:
            return
        labels = dict(self.env['sms.sms']._fields['failure_type']._description_selection(self.env))
        error = reason or labels.get(failure_type) or failure_type
        # a report can also come in after the provider first accepted the text
        sent = traces.filtered(lambda t: t.state not in ('outgoing', 'processing'))
        (traces if bounced else sent)._mark('bounced', error=error)
        if not bounced:
            (traces - sent)._mark('failed', error=error)
