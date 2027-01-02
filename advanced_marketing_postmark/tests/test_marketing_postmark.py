from unittest.mock import patch

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestMarketingPostmark(TransactionCase):

    def test_marketing_stream(self):
        params = self.env['ir.config_parameter'].sudo()
        params.set_param('postmark_email.enabled', 'True')
        params.set_param('postmark_email.server_token', 'token')
        stream = self.env['postmark.message.stream'].create({
            'name': 'News', 'stream_id': 'news', 'stream_type': 'Broadcasts'})
        params.set_param('advanced_marketing_postmark.stream_id', stream.id)
        payloads = []

        def request(_self, method, path, payload=None, **kwargs):
            payloads.append(payload)
            return {'MessageID': 'x'}

        mails = self.env['mail.mail'].create([
            {'subject': name, 'body_html': '<p>Hi</p>', 'email_to': 'alex@example.com',
             'email_from': 'us@example.com', 'is_marketing': marketing}
            for name, marketing in (('Invoice', False), ('News', True))])
        with patch.object(type(self.env['ir.mail_server']), '_disable_send', lambda self: False), \
                patch.object(type(self.env['postmark.api']), '_request', request):
            mails.send()
        self.assertEqual({p['Subject']: p.get('MessageStream') == 'news' for p in payloads},
                         {'Invoice': False, 'News': True})
