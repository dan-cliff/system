from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestMarketingAccounts(TransactionCase):

    def test_contact_link(self):
        account = self.env['advanced.account'].create({'name': 'Acme'})
        person = self.env['advanced.contact'].create({
            'name': 'Alex Example', 'email': 'alex@example.com', 'account_id': account.id})
        action = person.action_add_to_marketing_list()
        contact = self.env['advanced.marketing.contact'].search([('adv_contact_id', '=', person.id)])
        self.assertEqual((contact.email, contact.adv_account_id), ('alex@example.com', account))
        self.assertEqual(action['res_model'], 'advanced.marketing.add.to.list')
        person.action_add_to_marketing_list()
        self.assertEqual(self.env['advanced.marketing.contact'].search_count([('adv_contact_id', '=', person.id)]), 1)
        person.email = 'new@example.com'
        self.assertEqual(contact.email, 'new@example.com')
        with Form(self.env['advanced.marketing.contact']) as form:
            form.adv_contact_id = person
            self.assertEqual(form.name, 'Alex Example')
            self.assertEqual(form.adv_account_id, account)
