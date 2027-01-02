import secrets

from odoo import api, fields, models

EVENT_DATES = {
    'sent': 'sent_date', 'opened': 'open_date', 'clicked': 'click_date', 'replied': 'reply_date',
    'bounced': 'bounce_date', 'unsubscribed': 'unsubscribe_date',
}


class AdvancedMarketingTrace(models.Model):
    """One message to one recipient, and what happened to it."""
    _name = 'advanced.marketing.trace'
    _description = 'Marketing Message'
    _order = 'id desc'
    _rec_name = 'recipient_name'

    token = fields.Char(required=True, index=True, copy=False, readonly=True,
                        default=lambda self: secrets.token_urlsafe(9))
    mailing_id = fields.Many2one('advanced.marketing.mailing', string="Mailing", required=True,
                                 ondelete='cascade', index=True)
    campaign_id = fields.Many2one(related='mailing_id.campaign_id', store=True, index=True)
    company_id = fields.Many2one(related='mailing_id.company_id', store=True, index=True)
    automation_id = fields.Many2one(related='mailing_id.automation_id', store=True, index='btree_not_null')
    channel = fields.Selection(related='mailing_id.channel', store=True)
    run_id = fields.Many2one('advanced.marketing.run', string="Automation Step", ondelete='set null',
                             index='btree_not_null')
    is_test = fields.Boolean("Test")
    res_model = fields.Char("Recipient Model", index=True)
    res_id = fields.Many2oneReference("Recipient Record", model_field='res_model', index=True)
    recipient_name = fields.Char("Recipient")
    email = fields.Char(index='btree_not_null')
    phone = fields.Char("Mobile")
    state = fields.Selection([
        ('outgoing', "Waiting"), ('processing', "Processing"), ('sent', "Sent"), ('opened', "Opened"),
        ('clicked', "Clicked"), ('replied', "Replied"), ('bounced', "Bounced"), ('failed', "Failed"),
        ('cancelled', "Not Sent"),
    ], string="Status", default='outgoing', required=True, index=True)
    reason = fields.Selection([
        ('blacklisted', "On the blocklist"), ('duplicate', "Same address twice"),
        ('missing', "No usable address"), ('cancelled', "Mailing cancelled"),
    ], string="Why Not Sent")
    error = fields.Char("Error")
    message_id = fields.Char("Message-ID", index='btree_not_null')
    mail_id = fields.Many2one('mail.mail', string="Outgoing Email", ondelete='set null', index='btree_not_null')
    sms_uuid = fields.Char("SMS UUID", index='btree_not_null')
    sent_date = fields.Datetime("Sent On")
    open_date = fields.Datetime("Opened On")
    click_date = fields.Datetime("Clicked On")
    reply_date = fields.Datetime("Replied On")
    bounce_date = fields.Datetime("Bounced On")
    unsubscribe_date = fields.Datetime("Unsubscribed On")
    click_ids = fields.One2many('advanced.marketing.link.click', 'trace_id', string="Clicks")

    _token_uniq = models.Constraint('unique (token)', "Tracking tokens are unique.")

    # Id and SMS code in Odoo's Email / SMS Marketing: old links hold them
    legacy_id = fields.Integer(readonly=True, index='btree_not_null')
    legacy_code = fields.Char(readonly=True)

    def _mark(self, event, error=False):
        """Record an event: sent, opened, clicked, replied, bounced, unsubscribed or failed.

        Every email provider and SMS engine reports through here, so statistics
        and automations work the same whichever one is in use.
        """
        now = fields.Datetime.now()
        order = ['outgoing', 'processing', 'sent', 'opened', 'clicked', 'replied']
        fresh = self.browse()
        for trace in self:
            vals = {}
            if event == 'failed':
                if trace.state not in ('outgoing', 'processing'):
                    continue
                vals = {'state': 'failed', 'error': error}
            else:
                date_field = EVENT_DATES[event]
                if trace[date_field]:
                    continue
                vals[date_field] = now
                if event in ('opened', 'clicked', 'replied'):
                    # a click or reply proves the message was sent and seen
                    vals['sent_date'] = trace.sent_date or now
                    if trace.channel == 'email':
                        vals['open_date'] = trace.open_date or now
                if event == 'bounced':
                    vals.update(state='bounced', error=error)
                elif event != 'unsubscribed' and (
                        trace.state not in order or order.index(event) > order.index(trace.state)):
                    vals['state'] = event
            trace.write(vals)
            fresh |= trace
        if fresh and event not in ('sent', 'failed', 'unsubscribed'):
            fresh.filtered('run_id').run_id._on_message_event(event)
            if event in ('clicked', 'replied'):
                fresh.filtered(lambda t: t.run_id and t.channel == 'email').run_id._on_message_event('opened')
        return fresh

    @api.model
    def _statistics(self, group_field, ids):
        """Totals and rates per record of `group_field`: {id: {...}}."""
        if not ids:
            return {}
        result = {}
        rows = self._read_group(
            [(group_field, 'in', ids), ('is_test', '=', False)], [group_field, 'channel'],
            ['__count', 'sent_date:count', 'open_date:count', 'click_date:count', 'reply_date:count',
             'bounce_date:count', 'unsubscribe_date:count'])
        for record, channel, total, sent, opened, clicked, replied, bounced, unsubscribed in rows:
            stats = result.setdefault(record.id, dict.fromkeys(
                ('total', 'sent', 'email_sent', 'opened', 'clicked', 'replied', 'bounced', 'unsubscribed'), 0))
            stats['total'] += total
            stats['sent'] += sent
            stats['email_sent'] += sent if channel == 'email' else 0
            stats['opened'] += opened
            stats['clicked'] += clicked
            stats['replied'] += replied
            stats['bounced'] += bounced
            stats['unsubscribed'] += unsubscribed
        for stats in result.values():
            sent = stats['sent'] or 1
            stats['delivered'] = max(stats['sent'] - stats['bounced'], 0)
            stats['delivery_rate'] = round(100.0 * stats['delivered'] / sent, 1)
            # text messages can't report being opened
            stats['open_rate'] = round(100.0 * stats['opened'] / (stats['email_sent'] or 1), 1)
            for key, name in (('clicked', 'click_rate'), ('replied', 'reply_rate'),
                              ('bounced', 'bounce_rate'), ('unsubscribed', 'unsubscribe_rate')):
                stats[name] = round(100.0 * stats[key] / sent, 1)
        return result

    def action_open_recipient(self):
        self.ensure_one()
        if self.res_model not in self.env or not self.res_id:
            return False
        return {
            'type': 'ir.actions.act_window', 'res_model': self.res_model, 'res_id': self.res_id,
            'views': [(False, 'form')],
        }
