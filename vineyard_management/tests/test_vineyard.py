from datetime import date, datetime, timedelta

from psycopg2 import IntegrityError

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger


@tagged('post_install', '-at_install')
class TestVineyard(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.env.company.vineyard_season_month = '7'
        cls.shiraz = cls.env.ref('vineyard_management.variety_shiraz')
        cls.site = cls.env['vineyard.vineyard'].create({'name': 'Home Vineyard', 'code': 'HV'})
        cls.block = cls.env['vineyard.block'].create({
            'name': 'North Slope', 'code': 'B1', 'vineyard_id': cls.site.id, 'variety_id': cls.shiraz.id,
            'area': 2, 'row_spacing': 2.5, 'vine_spacing': 1.6,
        })
        cls.planting_new = cls.env.ref('vineyard_management.planting_type_new_planting')
        cls.planting_lost = cls.env.ref('vineyard_management.planting_type_vines_lost')

    def _plant(self, quantity, **vals):
        planting = self.env['vineyard.planting'].create({
            'block_id': self.block.id, 'type_id': self.planting_new.id, 'quantity': quantity,
            'date': date(2025, 9, 1), **vals})
        planting.action_done()
        return planting

    def _harvest(self, **vals):
        return self.env['vineyard.harvest'].create({
            'block_id': self.block.id, 'date_planned': date(2026, 3, 10), **vals})

    def test_block_vines(self):
        self.assertEqual(self.block.display_name, 'HV-B1 North Slope')
        self.assertEqual(self.block.vine_capacity, 5000)
        self.assertEqual(self.block.state, 'planned')
        self._plant(4800)
        self.assertEqual(self.block.state, 'planted')
        self.assertEqual(self.block.year_planted, date(2025, 1, 1))
        self._plant(100, type_id=self.planting_lost.id, reason='Frost')
        self.assertEqual(self.block.vine_count, 4700)
        self.assertEqual(self.site.vine_count, 4700)
        with self.assertRaises(ValidationError):
            self._plant(5000, type_id=self.planting_lost.id)

    def test_planned_planting(self):
        """A planting in the future is only a plan: it adds no vines yet."""
        planting = self.env['vineyard.planting'].create({
            'block_id': self.block.id, 'type_id': self.planting_new.id, 'quantity': 10,
            'date': fields.Date.today() + timedelta(days=30)})
        self.assertEqual(planting.variety_id, self.shiraz)
        self.assertEqual(self.block.vine_count, 0)
        with self.assertRaises(UserError):
            planting.action_done()

    def test_vintage(self):
        company = self.env.company
        self.assertEqual(company._vineyard_vintage(date(2026, 12, 28)), date(2027, 1, 1))
        self.assertEqual(company._vineyard_vintage(date(2027, 3, 1)), date(2027, 1, 1))
        company.vineyard_season_month = '1'
        self.assertEqual(company._vineyard_vintage(date(2026, 10, 1)), date(2026, 1, 1))

    def test_sample(self):
        sample = self.env['vineyard.sample'].create({
            'block_id': self.block.id, 'date': datetime(2026, 2, 20, 2, 0), 'brix': 23.4, 'ph': 3.45})
        self.assertAlmostEqual(sample.baume, 13.0)
        self.assertEqual(sample.vintage, date(2026, 1, 1))
        with self.assertRaises(ValidationError):
            sample.ph = 34.5

    def test_harvest(self):
        self._plant(4800)
        harvest = self._harvest()
        self.assertEqual(harvest.vintage, date(2026, 1, 1))
        self.assertEqual(harvest.variety_id, self.shiraz)
        with self.assertRaises(UserError):
            harvest.action_complete()
        harvest.action_start()
        picks = self.env['vineyard.harvest.pick'].create([
            {'harvest_id': harvest.id, 'gross_weight': 5400, 'tare_weight': 400, 'bin_count': 10},
            {'harvest_id': harvest.id, 'gross_weight': 3300, 'tare_weight': 300, 'bin_count': 6}])
        self.assertTrue(picks[0].name.startswith('26-HV-B1-'))
        self.assertNotEqual(picks[0].name, picks[1].name)
        self.assertEqual(harvest.net_weight, 8000)
        self.assertEqual(harvest.yield_per_ha, 4)
        harvest.action_complete()
        self.assertEqual(self.block.state, 'producing')
        with self.assertRaises(UserError):
            picks[0].gross_weight = 1
        with self.assertRaises(UserError):
            picks[0].unlink()
        with self.assertRaises(ValidationError):
            self.env['vineyard.harvest.pick'].create({
                'harvest_id': self._harvest().id, 'gross_weight': 10, 'tare_weight': 20})

    def test_vintage_kept_on_first_january(self):
        harvest = self._harvest(vintage='2026-05-04')
        self.assertEqual(harvest.vintage, date(2026, 1, 1))
        harvest.vintage = date(2027, 6, 1)
        self.assertEqual(harvest.vintage, date(2027, 1, 1))

    def test_photo_has_one_parent(self):
        with self.assertRaises(IntegrityError), mute_logger('odoo.sql_db'):
            self.env['vineyard.photo'].create({
                'image_1920': 'R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7'})

    def test_forms(self):
        """Every form opens and saves a new record."""
        with Form(self.env['vineyard.inspection']) as form:
            form.block_id = self.block
            with form.finding_ids.new() as finding:
                finding.issue_id = self.env.ref('vineyard_management.issue_powdery_mildew')
                finding.affected = 5
        self.assertEqual(form.record.finding_count, 1)
        with Form(self.env['vineyard.observation']) as form:
            form.name = 'Frost'
            form.block_id = self.block
        self.assertEqual(form.record.vineyard_id, self.site)
        with Form(self.env['vineyard.harvest']) as form:
            form.block_id = self.block
            with form.pick_ids.new() as pick:
                pick.gross_weight = 500
        self.assertEqual(form.record.net_weight, 500)
        for model in ('vineyard.planting', 'vineyard.sample'):
            with Form(self.env[model]) as form:
                form.block_id = self.block
                if model == 'vineyard.planting':
                    form.quantity = 5

    # ── Permissions ──────────────────────────────────────────────────────
    def _user(self, login, *groups):
        return new_test_user(self.env, login=login, groups=','.join(
            ['base.group_user'] + [f'vineyard_management.group_{group}' for group in groups]))

    def test_no_permission_sees_nothing(self):
        user = self._user('vy_none', 'vineyard_user')
        self.assertFalse(self.env['vineyard.block'].with_user(user).search([]))
        with self.assertRaises(AccessError):
            self.block.with_user(user).read(['name'])

    def test_create_only(self):
        user = self._user('vy_create', 'harvest_create_only', 'block_view_all')
        harvest = self.env['vineyard.harvest'].with_user(user).create({
            'block_id': self.block.id, 'pick_ids': [(0, 0, {'gross_weight': 100})]})
        self.assertTrue(harvest.pick_ids.name)
        with self.assertRaises(AccessError):
            harvest.write({'notes': 'x'})
        with self.assertRaises(AccessError):
            harvest.pick_ids.unlink()

    def test_edit_own_and_complete(self):
        user = self._user('vy_own', 'harvest_edit_own', 'block_view_all')
        other = self._harvest()
        mine = self.env['vineyard.harvest'].with_user(user).create({
            'block_id': self.block.id, 'pick_ids': [(0, 0, {'gross_weight': 100})]})
        mine.notes = 'Mine'
        with self.assertRaises(AccessError):
            other.with_user(user).read(['name'])
        with self.assertRaises(AccessError):
            mine.action_complete()
        user.group_ids += self.env.ref('vineyard_management.group_harvest_complete')
        mine.action_complete()
        self.assertEqual(mine.state, 'done')
        with self.assertRaises(AccessError):
            other.with_user(user).action_cancel()

    def test_photos_follow_their_record(self):
        user = self._user('vy_photo', 'observation_edit_own', 'vineyard_view_all')
        image = 'R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7'
        mine = self.env['vineyard.observation'].with_user(user).create({
            'name': 'Birds', 'vineyard_id': self.site.id, 'photo_ids': [(0, 0, {'image_1920': image})]})
        self.assertTrue(mine.photo_ids)
        inspection = self.env['vineyard.inspection'].create({
            'block_id': self.block.id, 'photo_ids': [(0, 0, {'image_1920': image})]})
        with self.assertRaises(AccessError):
            inspection.photo_ids.with_user(user).read(['name'])

    def test_team(self):
        manager, worker = self._user('vy_mgr', 'harvest_edit_team', 'block_view_all'), self._user('vy_worker')
        boss = self.env['hr.employee'].create({'name': 'Boss', 'user_id': manager.id})
        self.env['hr.employee'].create({'name': 'Worker', 'user_id': worker.id, 'parent_id': boss.id})
        team = self._harvest(responsible_person_id=worker.id)
        team.with_user(manager).notes = 'Seen'
        with self.assertRaises(AccessError):
            self._harvest(responsible_person_id=self.env.ref('base.user_admin').id).with_user(manager).read(['name'])
