from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestCompanyRemoval(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env['res.company']
        cls.main = Company._get_main_company()
        cls.parent = Company.create({'name': 'Removal Parent'})
        cls.doomed = Company.create({'name': 'Removal Doomed', 'parent_id': cls.parent.id})
        cls.branch = Company.create({'name': 'Removal Branch', 'parent_id': cls.doomed.id})
        cls.sibling = Company.create({'name': 'Removal Sibling', 'parent_id': cls.parent.id})
        cls.admin = new_test_user(
            cls.env, 'removal_admin', groups='base.group_user,company_removal.group_company_removal_admin',
            company_id=cls.main.id,
            company_ids=[(6, 0, (cls.main | cls.parent | cls.doomed | cls.branch | cls.sibling).ids)])

        Partner = cls.env['res.partner']
        cls.own = Partner.create({'name': 'Own', 'company_id': cls.doomed.id})
        cls.own_branch = Partner.create({'name': 'Own Branch', 'company_id': cls.branch.id})
        cls.own_archived = Partner.create({'name': 'Old', 'company_id': cls.doomed.id, 'active': False})
        cls.other = Partner.create({'name': 'Other', 'company_id': cls.sibling.id})
        cls.shared = Partner.create({'name': 'Shared', 'company_id': False})
        cls.sequence = cls.env['ir.sequence'].create({
            'name': 'Doomed', 'implementation': 'standard', 'company_id': cls.doomed.id})

    def _wizard(self, operation, company=None, user=None):
        return self.env['company.removal.wizard'].with_user(user or self.admin).create({
            'target_id': (company or self.doomed).id, 'operation': operation})

    def _run(self, operation, company=None, user=None):
        company = company or self.doomed
        wizard = self._wizard(operation, company, user)
        self.assertFalse(wizard.blockers)
        wizard.write({'confirm_name': company.name, 'accept_attention': True})
        wizard.action_confirm()
        return self.env['company.removal.log'].search([], limit=1)

    # Archive ----------------------------------------------------------

    def test_archive_and_restore(self):
        log = self._run('archive')
        self.assertFalse(self.doomed.active or self.branch.active)
        self.assertFalse(self.own.active or self.own_branch.active or self.sequence.active)
        self.assertFalse(self.doomed.partner_id.active)
        self.assertTrue(self.parent.active and self.sibling.active)
        self.assertTrue(self.other.active and self.shared.active and self.parent.partner_id.active)
        self.assertEqual((log.state, log.user_id), ('archived', self.admin))
        self.assertEqual(log.removed_company_ids, self.doomed | self.branch)

        log.with_user(self.admin).action_restore()
        self.assertTrue(self.doomed.active and self.branch.active)
        self.assertTrue(self.own.active and self.own_branch.active and self.sequence.active)
        self.assertFalse(self.own_archived.active, "It was archived before, so it stays archived")
        self.assertEqual(log.state, 'restored')
        with self.assertRaises(UserError):
            log.with_user(self.admin).action_restore()

    def test_archive_users(self):
        only = new_test_user(self.env, 'removal_only', company_id=self.doomed.id,
                             company_ids=[(6, 0, self.doomed.ids)])
        both = new_test_user(self.env, 'removal_both', company_id=self.doomed.id,
                             company_ids=[(6, 0, (self.doomed | self.sibling).ids)])
        log = self._run('archive')
        self.assertFalse(only.active)
        self.assertTrue(both.active and both.partner_id.active)
        self.assertEqual(both.company_id, self.sibling)
        log.with_user(self.admin).action_restore()
        self.assertTrue(only.active)
        self.assertEqual((only.company_id, both.company_id), (self.doomed, self.doomed))

    def test_restore_from_company(self):
        self._run('archive')
        self.doomed.with_user(self.admin).action_company_restore()
        self.assertTrue(self.doomed.active and self.own.active)

    def test_restore_needs_parent(self):
        log = self._run('archive', self.branch)
        self._run('archive', self.doomed)
        with self.assertRaises(UserError):
            log.with_user(self.admin).action_restore()

    # Delete -----------------------------------------------------------

    def test_delete(self):
        bank = self.env['res.partner.bank'].create({'acc_number': '123', 'partner_id': self.own.id})
        attachment = self.env['ir.attachment'].create({
            'name': 'a.txt', 'raw': b'a', 'res_model': 'res.partner', 'res_id': self.own.id})
        # Uploaded while working in the doomed company, on another's record.
        kept_attachment = self.env['ir.attachment'].create({
            'name': 'b.txt', 'raw': b'b', 'res_model': 'res.partner', 'res_id': self.other.id,
            'company_id': self.doomed.id})
        messages = self.own.message_post(body='Hello')
        other_message = self.other.message_post(body='Hello')
        child = self.env['res.partner'].create({'name': 'Child', 'parent_id': self.own.id})
        child.company_id = self.sibling
        ids = (self.doomed | self.branch).ids

        log = self._run('delete')
        self.assertFalse(self.env['res.company'].with_context(active_test=False).search([('id', 'in', ids)]))
        for record in (self.own, self.own_branch, self.own_archived, self.sequence, bank, attachment, messages):
            self.assertFalse(record.exists(), record)
        for record in (self.other, self.shared, kept_attachment, other_message, child, self.sibling, self.parent):
            self.assertTrue(record.exists(), record)
        self.assertFalse(kept_attachment.company_id or child.parent_id)
        self.assertEqual(log.state, 'deleted')
        self.assertIn('Removal Branch', log.company_names)

    def test_delete_archived_company(self):
        self._run('archive')
        self._run('delete')
        self.assertFalse(self.doomed.exists())

    def test_delete_users(self):
        only = new_test_user(self.env, 'removal_only', company_id=self.doomed.id,
                             company_ids=[(6, 0, self.doomed.ids)])
        both = new_test_user(self.env, 'removal_both', company_id=self.doomed.id,
                             company_ids=[(6, 0, (self.doomed | self.sibling).ids)])
        self._run('delete')
        self.assertTrue(only.exists() and both.exists(), "Users are never deleted: records name them")
        self.assertFalse(only.active)
        self.assertEqual((only.company_id, both.company_id), (self.parent, self.sibling))
        self.assertTrue(both.active)

    def test_delete_keeps_contact_used_elsewhere(self):
        # The sibling can't do without this contact, so it stays.
        self.sibling.partner_id = self.own
        log = self._run('delete')
        self.assertTrue(self.own.exists() and self.own.active)
        self.assertFalse(self.own.company_id)
        self.assertIn('keep', log.line_ids.mapped('effect'))

    def test_actions_menu_archive(self):
        company = self.doomed.with_user(self.admin).with_context(company_removal_ui=True)
        self.assertEqual(company.action_archive()['res_model'], 'company.removal.wizard')
        self.assertTrue(self.doomed.active)
        self._run('archive')
        company.action_unarchive()
        self.assertTrue(self.doomed.active and self.own.active)

    def test_user_is_listed_once(self):
        new_test_user(self.env, 'removal_only', name='Only Here', company_id=self.doomed.id,
                      company_ids=[(6, 0, self.doomed.ids)])
        wizard = self._wizard('delete')
        self.assertIn('Only Here', wizard.archive_user_names)
        self.assertNotIn('Only Here', wizard.move_user_names or '')

    # Safeguards -------------------------------------------------------

    def test_name_must_match(self):
        wizard = self._wizard('delete')
        wizard.confirm_name = 'Something else'
        with self.assertRaises(UserError):
            wizard.action_confirm()
        self.assertTrue(self.doomed.exists())

    def test_main_company_is_protected(self):
        for operation in ('archive', 'delete'):
            wizard = self._wizard(operation, self.main)
            self.assertTrue(wizard.blockers)
            wizard.write({'confirm_name': self.main.name, 'accept_attention': True})
            with self.assertRaises(UserError):
                wizard.action_confirm()

    def test_needs_another_company(self):
        user = new_test_user(
            self.env, 'removal_single', groups='base.group_user,company_removal.group_company_removal_admin',
            company_id=self.doomed.id, company_ids=[(6, 0, self.doomed.ids)])
        self.assertTrue(self._wizard('archive', user=user).blockers)

    def test_permissions(self):
        archiver = new_test_user(
            self.env, 'removal_archiver', groups='base.group_user,company_removal.group_company_archive',
            company_id=self.main.id)
        with self.assertRaises(AccessError):
            self._wizard('delete', user=archiver)
        wizard = self._wizard('archive', user=archiver)
        with self.assertRaises(AccessError):
            wizard.operation = 'delete'
            wizard.confirm_name = self.doomed.name
            wizard.action_confirm()
        nobody = new_test_user(self.env, 'removal_nobody', company_id=self.main.id)
        with self.assertRaises(AccessError):
            self._wizard('archive', user=nobody)
        with self.assertRaises(AccessError):
            self.doomed.with_user(nobody).action_company_restore()


# Its own class, so its own transaction: together with the other tests it would
# hold more locks than PostgreSQL allows by default when every app is installed.
@tagged('post_install', '-at_install')
class TestCompanyRemovalAccounting(TransactionCase):

    def test_delete_posted_entries(self):
        if 'account.move' not in self.env:
            self.skipTest("Accounting is not installed")
        lone = self.env['res.company'].create({'name': 'Removal Books'})
        main = self.env['res.company']._get_main_company()
        admin = new_test_user(
            self.env, 'removal_admin', groups='base.group_user,company_removal.group_company_removal_admin',
            company_id=main.id, company_ids=[(6, 0, (main | lone).ids)])
        accounts = self.env['account.account'].with_company(lone).create([
            {'name': 'A', 'code': '900001', 'account_type': 'asset_current', 'company_ids': [(6, 0, lone.ids)]},
            {'name': 'B', 'code': '900002', 'account_type': 'income', 'company_ids': [(6, 0, lone.ids)]},
        ])
        shared = self.env['account.account'].with_company(lone).create({
            'name': 'C', 'account_type': 'asset_current', 'code': '900003',
            'company_ids': [(6, 0, lone.ids)]})
        shared.with_company(main).code = '900003'
        shared.company_ids += main
        journal = self.env['account.journal'].with_company(lone).create({
            'name': 'M', 'code': 'MRM', 'type': 'general', 'company_id': lone.id})
        move = self.env['account.move'].with_company(lone).create({
            'journal_id': journal.id,
            'line_ids': [(0, 0, {'account_id': accounts[0].id, 'debit': 10}),
                         (0, 0, {'account_id': accounts[1].id, 'credit': 10})]})
        move.action_post()
        lines = move.line_ids

        wizard = self.env['company.removal.wizard'].with_user(admin).create({
            'target_id': lone.id, 'operation': 'delete'})
        self.assertTrue(wizard.attention)
        wizard.confirm_name = lone.name
        with self.assertRaises(UserError):
            wizard.action_confirm()
        wizard.accept_attention = True
        wizard.action_confirm()
        for record in (lone, move, lines, journal, accounts):
            self.assertFalse(record.exists(), record)
        self.assertEqual(shared.exists().company_ids, main)
