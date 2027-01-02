from odoo.exceptions import AccessError
from odoo.tests import Form, TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestVideoIdeaCompany(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.crafts, cls.wildlife = cls.env['res.company'].create([{'name': 'Crafts'}, {'name': 'Wildlife'}])
        cls.user = new_test_user(
            cls.env, 'video_user', groups='video_production.group_video_production_user,base.group_multi_company',
            company_id=cls.crafts.id, company_ids=[(6, 0, (cls.crafts | cls.wildlife).ids)])

    def _ideas(self, *companies):
        """Ideas as the user sees them with only these companies switched on."""
        allowed = [company.id for company in companies]
        return self.env['video.idea'].with_user(self.user).with_context(allowed_company_ids=allowed)

    def test_form(self):
        with Form(self._ideas(self.crafts, self.wildlife)) as form:
            form.name = 'Two companies'
            self.assertEqual(form.company_ids.ids, self.crafts.ids)
            form.company_ids.add(self.wildlife)
        self.assertEqual(form.record.company_ids, self.crafts | self.wildlife)

    def test_visibility(self):
        Idea = self.env['video.idea']
        crafts = Idea.create({'name': 'Crafts', 'company_ids': [(6, 0, self.crafts.ids)]})
        both = Idea.create({'name': 'Both', 'company_ids': [(6, 0, (self.crafts | self.wildlife).ids)]})
        shared = Idea.create({'name': 'Shared', 'company_ids': False})
        ideas = crafts | both | shared
        domain = [('id', 'in', ideas.ids)]
        self.assertEqual(self._ideas(self.crafts).search(domain), ideas)
        self.assertEqual(self._ideas(self.wildlife).search(domain), both | shared)
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            self._ideas(self.wildlife).browse(crafts.id).read(['name'])

    def test_edit_keeps_companies_switched_off(self):
        idea = self.env['video.idea'].create({
            'name': 'Both', 'company_ids': [(6, 0, (self.crafts | self.wildlife).ids)]})
        self.env.invalidate_all()
        with Form(self._ideas(self.wildlife).browse(idea.id)) as form:
            self.assertEqual(form.company_ids.ids, self.wildlife.ids)
            form.name = 'Changed'
        self.env.invalidate_all()
        self.assertEqual(idea.company_ids, self.crafts | self.wildlife)

    def test_promote_company(self):
        idea = self._ideas(self.crafts, self.wildlife).create({
            'name': 'Wildlife only', 'company_ids': [(6, 0, self.wildlife.ids)]})
        idea.action_promote_to_production()
        self.assertEqual(idea.production_id.company_id, self.wildlife)
        idea = self._ideas(self.crafts, self.wildlife).create({'name': 'Shared', 'company_ids': False})
        idea.action_promote_to_production()
        self.assertEqual(idea.production_id.company_id, self.crafts)
