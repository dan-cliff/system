from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestSocialPlatformAccounts(TransactionCase):

    def test_paying_account_sets_the_partner(self):
        account = self.env['advanced.account'].create({'name': 'Google Ads'})
        contact = self.env['advanced.contact'].create({'name': 'Gail', 'account_id': account.id})
        platform = self.env.ref('social_manager.platform_youtube')
        with Form(platform) as form:
            form.is_monetised = True
            form.adv_account_id = account
        self.assertEqual(platform.partner_id, account.partner_id)
        platform.adv_contact_id = contact
        self.assertEqual(platform.partner_id, contact.partner_id)
        platform.partner_id = account.partner_id
        self.assertEqual(platform.adv_account_id, account)
        self.assertFalse(platform.adv_contact_id)
