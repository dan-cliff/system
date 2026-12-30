from odoo.tests import Form, tagged

from odoo.addons.event_management.tests.common import EventCase


@tagged('post_install', '-at_install')
class TestRegistrationAccounts(EventCase):

    def test_pick_contact(self):
        account = self.env['advanced.account'].create({'name': 'Acme Pty Ltd'})
        contact = self.env['advanced.contact'].create({
            'name': 'Jane Smith', 'email': 'jane@example.com', 'account_id': account.id})
        with Form(self.env['em.registration']) as form:
            form.event_id = self.event
            form.adv_contact_id = contact
            self.assertEqual(form.adv_account_id, account)
            self.assertEqual(form.contact_name, 'Jane Smith')
        self.assertEqual(form.save().partner_id, contact.partner_id)

    def test_website_registration_joins(self):
        registration = self._register()
        self.assertEqual(registration.adv_contact_id.partner_id, registration.partner_id)
