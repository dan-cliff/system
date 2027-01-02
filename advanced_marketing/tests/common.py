from contextlib import contextmanager
from unittest.mock import patch

from odoo.tests import TransactionCase


class MarketingCommon(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.email = 'admin@example.com'
        # each test says which provider sends
        for name in ('postmark_email.enabled', 'mandrill_mail.enabled', 'twilio_notifications.enabled'):
            cls.env['ir.config_parameter'].sudo().set_param(name, False)
        cls.Mailing = cls.env['advanced.marketing.mailing']
        cls.Contact = cls.env['advanced.marketing.contact']
        cls.mailing_list = cls.env['advanced.marketing.list'].create({'name': 'News'})
        cls.contacts = cls.Contact.create([
            {'name': f'{name} Example', 'email': f'{name.lower()}@example.com', 'phone': f'+6141234567{index}'}
            for index, name in enumerate(('Alex', 'Billie', 'Casey'))])
        cls.mailing_list._subscribe(cls.contacts)

    @classmethod
    def _mailing(cls, **vals):
        design = {'version': 1, 'settings': {}, 'blocks': [
            {'id': 'a', 'type': 'text', 'html': '<p>Hi {{first_name|there}}</p>'},
            {'id': 'b', 'type': 'button', 'label': 'Shop', 'url': 'https://example.com/shop?a=1&b=2'}]}
        return cls.Mailing.create({
            'subject': 'Hello {{first_name}}', 'email_from': 'us@example.com', 'list_ids': [(6, 0, cls.mailing_list.ids)],
            **({'sms_body': 'Hi {{first_name}}, see https://example.com/shop'} if vals.get('channel') == 'sms'
               else {'design': design}), **vals})

    def setUp(self):
        super().setUp()
        # tests run in one transaction that is rolled back
        progress = patch.object(type(self.env['ir.cron']), '_commit_progress', lambda *args, **kwargs: 3600.0)
        progress.start()
        self.addCleanup(progress.stop)

    @contextmanager
    def collect_mails(self):
        """The emails handed to the provider."""
        sent = []

        def send_email(server, message, *args, **kwargs):
            sent.append(message)
            return message['Message-Id']

        Server = type(self.env['ir.mail_server'])
        with patch.object(Server, 'send_email', send_email), \
                patch.object(Server, '_connect__', lambda *args, **kwargs: None), \
                patch.object(Server, '_disable_send', lambda server: False):
            yield sent

    def _run_mailings(self):
        self.Mailing.sudo()._cron_send_mailings()
