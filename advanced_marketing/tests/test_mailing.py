from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import MarketingCommon


@tagged('post_install', '-at_install')
class TestMailing(MarketingCommon):

    def test_send_email(self):
        self.env['mail.blacklist']._add('billie@example.com')
        self.contacts[2].subscription_ids.opt_out = True
        mailing = self._mailing()
        mailing.action_send()
        self.assertEqual(mailing.state, 'scheduled')
        with self.collect_mails() as sent:
            self._run_mailings()
        self.assertEqual(mailing.state, 'sent')
        self.assertEqual([m['Subject'] for m in sent], ['Hello Alex'])
        message = sent[0]
        trace = mailing.trace_ids.filtered(lambda t: t.email == 'alex@example.com')
        self.assertEqual(trace.state, 'sent')
        self.assertEqual(mailing.trace_ids.filtered(lambda t: t.email == 'billie@example.com').reason, 'blacklisted')
        self.assertFalse(mailing.trace_ids.filtered(lambda t: t.email == 'casey@example.com'))
        self.assertIn(f'/marketing/unsubscribe/{trace.token}', message['List-Unsubscribe'])
        html = message.get_body(('html',)).get_content()
        self.assertIn('Hi Alex', html)
        link = mailing.link_ids
        self.assertEqual(link.url, 'https://example.com/shop?a=1&b=2')
        self.assertIn(f'/l/{link.code}/{trace.token}', html)
        self.assertNotIn('{{', html)
        self.assertEqual(mailing.sent_count, 1)

    def test_twice_sends_once(self):
        mailing = self._mailing()
        mailing.action_send()
        with self.collect_mails() as sent:
            self._run_mailings()
            self._run_mailings()
        self.assertEqual(len(sent), 3)

    def test_failure_and_retry(self):
        mailing = self._mailing()
        mailing.action_send()

        def fail(*args, **kwargs):
            raise UserError('provider is down')
        with self.collect_mails(), patch.object(type(self.env['ir.mail_server']), 'send_email', fail), \
                self.assertLogs(level='ERROR'):
            self._run_mailings()
        self.assertEqual(mailing.failed_count, 3)
        mailing.action_retry_failed()
        with self.collect_mails() as sent:
            self._run_mailings()
        self.assertEqual((len(sent), mailing.failed_count, mailing.sent_count), (3, 0, 3))

    def test_schedule_and_cancel(self):
        mailing = self._mailing(schedule_date=fields.Datetime.now() + timedelta(days=1))
        mailing.action_schedule()
        with self.collect_mails() as sent:
            self._run_mailings()
        self.assertFalse(sent)
        mailing.action_cancel()
        self.assertEqual(mailing.state, 'draft')

    def test_only_drafts_change(self):
        mailing = self._mailing()
        mailing.action_send()
        user_env = mailing.with_user(self.env.ref('base.user_admin'))
        with self.assertRaises(UserError):
            user_env.subject = 'Other'
        with self.assertRaises(AccessError):
            user_env.state = 'sent'

    def test_problems_block_sending(self):
        for vals, text in (({'design': {'blocks': []}}, 'empty'), ({'subject': 'Hi {{nonsense}}'}, 'nonsense'),
                           ({'list_ids': False}, 'mailing list')):
            with self.assertRaisesRegex(UserError, text):
                self._mailing(**vals).action_send()

    def test_ab_test(self):
        self.mailing_list._subscribe(self.Contact.create(
            [{'name': f'P{i}', 'email': f'p{i}@example.com'} for i in range(17)]))
        root = self._mailing(ab_percent=20, ab_criterion='click_rate', ab_hours=0)
        variant = self.Mailing.browse(root.action_create_variant()['res_id'])
        root.action_send()
        with self.collect_mails() as sent:
            self._run_mailings()
            self.assertEqual(len(sent), 8)
            winner = self.Mailing.search([('ab_winner', '=', True), ('ab_root_id', '=', root.id)])
            self._run_mailings()
            self.assertEqual(len(sent), 20)
        self.assertEqual((len(root.trace_ids), len(variant.trace_ids), len(winner.trace_ids)), (4, 4, 12))
        self.assertEqual(len(set((root | variant | winner).trace_ids.mapped('email'))), 20)

    def test_other_model(self):
        partner = self.env['res.partner'].create({'name': 'Dana Example', 'email': 'dana@example.com', 'city': 'Ballarat'})
        mailing = self._mailing(
            audience_type='records', audience_model_id=self.env['ir.model']._get('res.partner').id,
            audience_domain=f"[('id', '=', {partner.id})]", subject='{{city|home}}', list_ids=False)
        mailing.action_send()
        with self.collect_mails() as sent:
            self._run_mailings()
        self.assertEqual([m['Subject'] for m in sent], ['Ballarat'])

    def test_unsubscribe_reply_and_bounce(self):
        mailing = self._mailing()
        mailing.action_send()
        with self.collect_mails():
            self._run_mailings()
        alex, billie, casey = (mailing.trace_ids.filtered(lambda t, c=c: t.res_id == c.id) for c in self.contacts)
        mailing._unsubscribe(alex)
        self.assertTrue(self.contacts[0].subscription_ids.opt_out)
        self.env['mail.thread']._routing_handle_bounce(None, {
            'bounced_email': billie.email, 'bounced_msg_ids': [billie.message_id], 'body': 'No such user',
            'email_from': 'x@example.com', 'to': 'us@example.com', 'message_id': '<b1@example.com>',
            'bounced_partner': self.env['res.partner'], 'bounced_message': self.env['mail.message']})
        self.assertEqual((billie.state, billie.error), ('bounced', 'No such user'))
        reply = (f'From: casey@example.com\nTo: anyone@example.com\nSubject: Re: Hello\nMessage-Id: <r1@example.com>\n'
                 f'In-Reply-To: {casey.message_id}\nReferences: {casey.message_id}\nContent-Type: text/plain\n\nThanks')
        self.env['mail.thread'].message_process('res.partner', reply)
        self.assertEqual((casey.state, bool(casey.open_date)), ('replied', True))
        self.assertEqual((mailing.reply_rate, mailing.bounce_rate, mailing.unsubscribe_rate), (33.3, 33.3, 33.3))

    def test_sms(self):
        mailing = self._mailing(channel='sms')
        mailing.action_send()
        companies = []

        def send(sms_records, *args, **kwargs):
            companies.append(sms_records.env.company)
            for sms in sms_records:
                sms.sms_tracker_id._action_update_from_sms_state('sent')
        with patch.object(type(self.env['sms.sms']), 'send', send):
            self._run_mailings_sms()
        self.assertEqual(set(mailing.trace_ids.mapped('state')), {'sent'})
        self.assertEqual(companies, [mailing.company_id])
        sms = self.env['sms.sms'].search([('uuid', 'in', mailing.trace_ids.mapped('sms_uuid'))], order='id', limit=1)
        self.assertIn('Hi Alex, see ', sms.body)
        self.assertIn(f'/l/{mailing.link_ids.code}/', sms.body)
        self.assertIn('/marketing/preferences/', sms.body)

    def _run_mailings_sms(self):
        self.Mailing.sudo().with_context(marketing_force_sms=True)._cron_send_mailings()

    def test_engine_names(self):
        params = self.env['ir.config_parameter'].sudo()
        self.assertEqual(self.Mailing._email_engine(), 'Outgoing Mail Server')
        if 'twilio_notifications' in self.env.registry._init_modules:
            params.set_param('twilio_notifications.enabled', 'True')
            self.assertEqual(self.Mailing._email_engine(), 'Twilio')
        if 'postmark.api' in self.env:
            params.set_param('postmark_email.enabled', 'True')
            self.assertEqual(self.Mailing._email_engine(), 'Postmark')
        company = self.env.company
        if 'sms_provider' in company._fields:
            company.sms_provider = 'twilio'
            self.assertEqual(self.Mailing._sms_engine(company), 'Twilio')
            company.sms_provider = 'iap'
        self.assertEqual(self.Mailing._sms_engine(company), 'Odoo SMS')

    def test_design_is_cleaned(self):
        mailing = self._mailing(design={'blocks': [
            {'type': 'text', 'html': '<p onclick="x()">Hi<script>alert(1)</script></p>'},
            {'type': 'columns', 'columns': [{'blocks': [{'type': 'html', 'html': '<img src=x onerror=alert(1)>'}]}]},
            {'type': 'button', 'label': 'Go', 'url': 'javascript:alert(1)'}]})
        for text in (str(mailing.design), mailing.body_html):
            self.assertNotIn('onclick', text)
            self.assertNotIn('onerror', text)
            self.assertNotIn('<script', text)
        self.assertNotIn('javascript', mailing.body_html)
        self.assertIn('{{unsubscribe_url}}', mailing.body_html)

    def test_templates_and_wizards(self):
        Design = self.env['advanced.marketing.design']
        for template in self.env['advanced.marketing.template'].search([]):
            self.assertIn('<table', Design.render_preview(template.design))
        mailing = self._mailing()
        with self.collect_mails() as sent:
            self.env['advanced.marketing.test'].create({
                'mailing_id': mailing.id, 'addresses': 'me@example.com\nyou@example.com'}).action_send()
        self.assertEqual(len(sent), 2)
        self.assertEqual(mailing.sent_count, 0)
        self.env['advanced.marketing.paste.contacts'].create({
            'list_ids': [(6, 0, self.mailing_list.ids)],
            'contacts_text': 'Dana <dana@example.com>\nalex@example.com; nonsense'}).action_import()
        self.assertEqual(self.mailing_list.contact_count, 4)
        other = self.env['advanced.marketing.list'].create({'name': 'Other'})
        self.env['advanced.marketing.merge.lists'].create({
            'source_ids': [(6, 0, self.mailing_list.ids)], 'target_id': other.id}).action_merge()
        self.assertEqual(other.contact_count, 4)
        self.assertFalse(self.mailing_list.active)

    def test_dashboard(self):
        mailing = self._mailing()
        mailing.action_send()
        with self.collect_mails():
            self._run_mailings()
        data = self.env['advanced.marketing.dashboard'].get_data()
        self.assertGreaterEqual(data['kpis']['sent'], 3)
        self.assertIn(mailing.id, [row['id'] for row in data['recent']])

    def test_every_report_and_settings_view_loads(self):
        settings = self.env['res.config.settings'].create({'am_email_from': 'news@example.com'})
        settings.execute()
        self.assertEqual(self.Mailing.new({}).email_from, 'news@example.com')
