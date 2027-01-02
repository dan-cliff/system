from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged

from .common import MarketingCommon

G = 'advanced_marketing.group_am_'


@tagged('post_install', '-at_install')
class TestAccess(MarketingCommon):

    def _user(self, login, *groups):
        return new_test_user(self.env, login, groups=','.join(['base.group_user', *(G + g for g in groups)]),
                             email=f'{login}@example.com')

    def test_own_and_send(self):
        keys = ('mailing', 'list', 'contact', 'automation', 'campaign', 'card', 'link')
        user = self._user('am_own', *(f'{k}_edit_own' for k in keys))
        foreign = self._mailing()
        foreign.responsible_person_id = self.env.ref('base.user_admin')
        self.assertNotIn(foreign, self.Mailing.with_user(user).search([]))
        mailing_list = self.env['advanced.marketing.list'].with_user(user).create({'name': 'Mine'})
        contact = self.Contact.with_user(user).create({'name': 'X', 'email': 'x@example.com'})
        mailing_list._subscribe(contact)
        mailing = self.Mailing.with_user(user).create({
            'subject': 'Mine', 'email_from': 'us@example.com', 'list_ids': [(6, 0, mailing_list.ids)]})
        mailing.subject = 'Mine 2'
        with self.assertRaises(AccessError):
            mailing.action_send()
        with self.assertRaises(AccessError):
            mailing.unlink()
        with self.assertRaises(AccessError):
            foreign.with_user(user).subject = 'x'
        user.group_ids += self.env.ref(G + 'mailing_send')
        mailing.design = {'blocks': [{'type': 'text', 'html': '<p>Hi</p>'}]}
        mailing.action_send()
        with self.collect_mails() as sent:
            self._run_mailings()
        self.assertEqual(len(sent), 1)
        self.assertEqual(mailing.sent_count, 1)
        self.assertEqual(len(mailing.trace_ids), 1)
        with self.assertRaises(AccessError):
            mailing.trace_ids.write({'state': 'failed'})

    def test_create_only_and_view_all(self):
        user = self._user('am_create', 'mailing_create_only')
        mailing = self.Mailing.with_user(user).create({'subject': 'A'})
        with self.assertRaises(AccessError):
            mailing.subject = 'B'
        viewer = self._user('am_view', 'mailing_view_all')
        self.assertTrue(mailing.with_user(viewer).subject)
        with self.assertRaises(AccessError):
            self.Mailing.with_user(viewer).create({'subject': 'A'})

    def test_automation_access_covers_messages(self):
        user = self._user('am_auto', 'automation_edit_own', 'list_view_all')
        automation = self.env['advanced.marketing.automation'].with_user(user).create({
            'name': 'A', 'list_ids': [(6, 0, self.mailing_list.ids)]})
        step = self.env['advanced.marketing.step'].with_user(user).create({
            'automation_id': automation.id, 'name': 'Mail', 'step_type': 'send_email'})
        step.mailing_subject = 'Changed'
        self.assertEqual(step.mailing_id.subject, 'Changed')
        # its own mailings only: the Mailings permissions are separate
        foreign = self._mailing()
        self.assertNotIn(foreign, self.Mailing.with_user(user).search([]))
        with self.assertRaises(AccessError):
            automation.action_launch()
        with self.assertRaises(AccessError):
            self.env['advanced.marketing.step'].with_user(user).create({
                'automation_id': automation.id, 'name': 'Code', 'step_type': 'server_action'})
        self.env['advanced.marketing.step'].with_user(user).browse(step.id).unlink()

    def test_audience_uses_senders_rights(self):
        """Recipients the sender may not read are never written to."""
        user = self._user('am_aud', 'mailing_edit_own', 'mailing_send')
        partner = self.env['res.partner'].create({'name': 'Hidden', 'email': 'hidden@example.com'})
        self.env['ir.rule'].create({
            'name': 'hide', 'model_id': self.env['ir.model']._get('res.partner').id,
            'domain_force': f"[('id', '!=', {partner.id})]"})
        mailing = self.Mailing.with_user(user).create({
            'subject': 'A', 'audience_type': 'records', 'email_from': 'us@example.com',
            'audience_model_id': self.env['ir.model']._get('res.partner').id,
            'audience_domain': "[('name', '=', 'Hidden')]"})
        self.assertEqual(mailing.audience_count, 0)

    def test_outsider(self):
        user = new_test_user(self.env, 'am_none', groups='base.group_user')
        with self.assertRaises(AccessError):
            self.Mailing.with_user(user).search([])
        with self.assertRaises(AccessError):
            self.env['advanced.marketing.dashboard'].with_user(user).get_data()
