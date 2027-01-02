from odoo.exceptions import AccessError, ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged

CHILDREN = ('video.shoot', 'video.edit.job', 'video.review', 'video.metadata')


@tagged('post_install', '-at_install')
class TestVideoCompanies(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.crafts, cls.wildlife = cls.env['res.company'].create([{'name': 'Crafts'}, {'name': 'Wildlife'}])
        cls.both = cls.crafts | cls.wildlife
        cls.user = new_test_user(
            cls.env, 'video_user', groups='video_production.group_video_production_user,base.group_multi_company',
            company_id=cls.crafts.id, company_ids=[(6, 0, cls.both.ids)])
        cls.production = cls.env['video.production'].create({
            'name': 'Nest boxes', 'company_ids': [(6, 0, cls.both.ids)]})

    def _as_user(self, record, *companies):
        return record.with_user(self.user).with_context(allowed_company_ids=[c.id for c in companies])

    def _child_vals(self, model):
        return {
            'video.shoot': {'name': 'S', 'date_start': '2027-02-01 09:00:00', 'date_stop': '2027-02-01 10:00:00'},
            'video.edit.job': {'name': 'E', 'editor_id': self.env.uid, 'date_deadline': '2027-02-01'},
            'video.review': {'name': 'R'},
            'video.metadata': {'youtube_title': 'M'},
        }[model]

    def test_production_companies(self):
        with self.assertRaises(ValidationError):
            self.production.company_ids = False
        # Code that only knows one company.
        production = self.env['video.production'].create({'name': 'One', 'company_id': self.wildlife.id})
        self.assertEqual((production.company_ids, production.company_id), (self.wildlife, self.wildlife))
        # The main company is always one of its companies.
        production.company_ids = self.crafts
        self.assertEqual(production.company_id, self.crafts)

    def test_children_take_the_companies(self):
        for model in CHILDREN:
            with self.subTest(model=model):
                # With only one company switched on, so the other can't be read.
                Model = self._as_user(self.env[model], self.wildlife)
                child = Model.create({**self._child_vals(model), 'production_id': self.production.id})
                self.env.flush_all()
                self.env.invalidate_all()
                self.assertEqual(child.sudo().with_user(self.env.user).company_ids, self.both)
                own = self.env[model].create({
                    **self._child_vals(model), 'production_id': self.production.id,
                    'company_ids': [(6, 0, self.crafts.ids)]})
                self.assertEqual(own.company_ids, self.crafts)

    def test_child_form(self):
        with Form(self._as_user(self.env['video.review'], self.crafts, self.wildlife)) as form:
            form.name = 'Cut'
            self.assertEqual(form.company_ids.ids, self.crafts.ids)
            form.production_id = self._as_user(self.production, self.crafts, self.wildlife)
            self.assertEqual(set(form.company_ids.ids), set(self.both.ids))
        self.assertEqual(form.record.company_ids, self.both)

    def test_visibility(self):
        self.production.company_ids = self.crafts
        records = [self.production] + [
            self.env[model].create({**self._child_vals(model), 'production_id': self.production.id})
            for model in CHILDREN]
        self.env.invalidate_all()
        for record in records:
            with self.subTest(model=record._name):
                self.assertTrue(self._as_user(record, self.crafts).search([('id', '=', record.id)]))
                self.assertFalse(self._as_user(record, self.wildlife).search([('id', '=', record.id)]))
                with self.assertRaises(AccessError):
                    self._as_user(record, self.wildlife).read(['display_name'])

    def test_child_of_a_hidden_production_opens(self):
        self.production.company_ids = self.crafts
        review = self.env['video.review'].create({
            'name': 'R', 'production_id': self.production.id, 'company_ids': [(6, 0, self.wildlife.ids)]})
        self.env.invalidate_all()
        with Form(self._as_user(review, self.wildlife)) as form:
            form.name = 'Renamed'
        self.assertEqual(review.name, 'Renamed')

    def test_promote_with_a_company_switched_off(self):
        idea = self.env['video.idea'].create({'name': 'Both', 'company_ids': [(6, 0, self.both.ids)]})
        self.env.invalidate_all()
        self._as_user(idea, self.wildlife).action_promote_to_production()
        self.env.invalidate_all()
        self.assertEqual(idea.production_id.company_ids, self.both)
        self.assertEqual(idea.production_id.company_id, self.wildlife)

    def test_same_company_check(self):
        """Records that must be of the same company can use a production of several."""
        Production = self.env['video.production']
        for company, found in ((self.crafts, True), (self.wildlife, True), (self.env.company, False)):
            self.assertEqual(
                bool(self.production.filtered_domain(Production._check_company_domain(company))), found)
            self.assertEqual(
                self.production in Production.search(Production._check_company_domain(company.ids)), found)
