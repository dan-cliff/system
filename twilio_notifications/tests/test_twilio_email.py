from unittest.mock import MagicMock, patch

from odoo.tests import TransactionCase, tagged

SEND = 'odoo.addons.twilio_notifications.models.ir_mail_server.requests.post'


@tagged('post_install', '-at_install')
class TestTwilioEmail(TransactionCase):

    def setUp(self):
        super().setUp()
        params = self.env['ir.config_parameter'].sudo()
        for name, value in (('enabled', 'True'), ('sid', 'AC1'), ('secret', 's'), ('from_email', 'us@example.com')):
            params.set_param(f'twilio_notifications.{name}', value)
        # the other providers would take over
        for name in ('postmark_email.enabled', 'mandrill_mail.enabled'):
            params.set_param(name, False)
        self.env['ir.mail_server'].search([]).active = False

    def _send(self, **vals):
        mail = self.env['mail.mail'].create({
            'subject': 'Hello', 'body_html': '<p>Hi</p>', 'email_to': 'alex@example.com', 'auto_delete': False, **vals})
        with patch.object(type(self.env['ir.mail_server']), '_disable_send', lambda self: False), \
                patch(SEND, return_value=MagicMock()) as post:
            mail.send()
        return mail, post

    def test_queued_mail_needs_no_smtp_server(self):
        mail, post = self._send()
        self.assertEqual(mail.state, 'sent', mail.failure_reason)
        post.assert_called_once()
        self.assertEqual(post.call_args.kwargs['json']['to'], [{'address': 'alex@example.com'}])
        self.assertNotIn('headers', post.call_args.kwargs['json']['content'])

    def test_unsubscribe_header_is_passed_on(self):
        _mail, post = self._send(headers=repr({
            'List-Unsubscribe': '<https://example.com/u>', 'List-Unsubscribe-Post': 'List-Unsubscribe=One-Click'}))
        self.assertEqual(post.call_args.kwargs['json']['content']['headers'], {
            'List-Unsubscribe': '<https://example.com/u>', 'List-Unsubscribe-Post': 'List-Unsubscribe=One-Click'})
