from datetime import date, datetime

from lxml import etree

from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, TransactionCase, new_test_user, tagged

MODELS = ('video.idea', 'video.production', 'video.shoot', 'video.edit.job', 'video.review', 'video.metadata')


@tagged('post_install', '-at_install')
class TestVideoBulkUpdate(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.crafts, cls.wildlife = cls.env['res.company'].create([{'name': 'Crafts'}, {'name': 'Wildlife'}])
        cls.both = cls.crafts | cls.wildlife
        common = {'company_id': cls.crafts.id, 'company_ids': [(6, 0, cls.both.ids)]}
        group = 'video_production.group_video_%s'
        multi = ',base.group_multi_company'
        cls.plain = new_test_user(cls.env, 'vp_plain', groups=group % 'production_user' + multi, **common)
        cls.bulk = new_test_user(cls.env, 'vp_bulk', groups=group % 'bulk_update' + multi, **common)
        cls.manager = new_test_user(cls.env, 'vp_manager', groups=group % 'production_manager' + multi, **common)
        cls.productions = cls.env['video.production'].create([
            {'name': name, 'company_ids': [(6, 0, cls.crafts.ids)], 'producer_id': cls.manager.id}
            for name in ('One', 'Two')])
        cls.ideas = cls.env['video.idea'].create([
            {'name': name, 'company_ids': [(6, 0, cls.crafts.ids)]} for name in ('One', 'Two')])

    def _children(self, model, **vals):
        return self.env[model].create([
            {'production_id': production.id, **vals} for production in self.productions])

    def _wizard(self, records, user=None, **vals):
        return self.env[f'{records._name}.bulk.update'].with_user(user or self.bulk).with_context(
            allowed_company_ids=self.both.ids, active_model=records._name, active_ids=records.ids).create(vals)

    def _apply(self, records, user=None, **vals):
        self._wizard(records, user, **vals).action_apply()
        self.env.flush_all()
        self.env.invalidate_all()

    # ------------------------------------------------------------------
    def test_permission(self):
        self.assertTrue(self.manager.has_group('video_production.group_video_bulk_update'))
        self.assertTrue(self.bulk.has_group('video_production.group_video_production_user'))
        self.assertFalse(self.plain.has_group('video_production.group_video_bulk_update'))
        wizard = self._wizard(self.ideas, update_video_type=True, video_type='vlog')
        with self.assertRaises(AccessError):
            self._wizard(self.ideas, self.plain, update_video_type=True, video_type='vlog')
        with self.assertRaises(AccessError):
            wizard.with_user(self.plain).sudo().action_apply()
        for model in MODELS:
            for user, shown in ((self.plain, False), (self.bulk, True)):
                with self.subTest(model=model, user=user.login):
                    view = self.env[model].with_user(user).get_views(
                        [(False, 'list'), (False, 'kanban')] if model in ('video.review', 'video.edit.job')
                        else [(False, 'list')], {'toolbar': True})['views']
                    arch = etree.fromstring(view['list']['arch'])
                    self.assertEqual(bool(arch.xpath("//header/button[@string='Bulk Update']")), shown)
                    if 'kanban' in view:
                        actions = view['kanban'].get('toolbar', {}).get('action', [])
                        self.assertEqual('Bulk Update' in [a['name'] for a in actions], shown)

    def test_forms(self):
        """Every field asked for is on the form, with its tick box."""
        expected = {
            'video.idea': 'stage_id kanban_state video_type tag_ids company_ids',
            'video.production': 'stage_id video_type partner_id producer_id editor_id thumbnail_artist_id '
                                'date_planned_shoot date_planned_edit date_planned_publish date_published '
                                'kanban_state company_ids tag_ids',
            'video.shoot': 'company_ids state',
            'video.edit.job': 'editor_id state date_deadline delivery_format company_ids',
            'video.review': 'state review_type request_owner_id deadline company_ids',
            'video.metadata': 'company_ids youtube_category platform_id channel_id playlist_id language visibility '
                              'made_for_kids age_restricted allow_comments allow_ratings scheduled_publish_dt',
        }
        org = ' org_division_id org_business_unit_id org_location_id org_department_id' \
            if 'org.division' in self.env else ''
        for model, names in expected.items():
            with self.subTest(model=model):
                arch = etree.fromstring(self.env[f'{model}.bulk.update'].with_user(self.bulk).get_view(
                    view_type='form')['arch'])
                shown = {node.get('name') for node in arch.iter('field')}
                for name in (names + org).split():
                    self.assertIn(name, shown)
                    self.assertTrue({f'update_{name}', f'mode_{name}'} & shown, name)

    def test_only_ticked_fields(self):
        tag_a, tag_b = self.env['video.production.tag'].create([{'name': 'Bulk A'}, {'name': 'Bulk B'}])
        self.productions.write({'tag_ids': [(6, 0, tag_a.ids)], 'editor_id': self.plain.id})
        stage = self.env['video.production.stage'].search([], limit=1, order='sequence desc')
        self._apply(
            self.productions, update_stage_id=True, stage_id=stage.id, update_editor_id=True,
            update_date_published=True, date_published='2027-01-15', video_type='vlog',
            mode_tag_ids='add', tag_ids=[(6, 0, tag_b.ids)])
        for production in self.productions:
            self.assertEqual(production.stage_id, stage)
            self.assertFalse(production.editor_id)  # ticked, left empty
            self.assertEqual(production.date_published, date(2027, 1, 15))
            self.assertEqual(production.video_type, 'tutorial')  # not ticked
            self.assertEqual(production.tag_ids, tag_a | tag_b)
        self._apply(self.productions, mode_tag_ids='remove', tag_ids=[(6, 0, tag_a.ids)])
        self.assertEqual(self.productions.tag_ids, tag_b)
        self._apply(self.productions, mode_tag_ids='replace')
        self.assertFalse(self.productions.tag_ids)

    def test_refused(self):
        for vals in ({}, {'update_producer_id': True}, {'update_stage_id': True},
                     {'mode_tag_ids': 'add'}, {'mode_company_ids': 'replace'}):
            with self.subTest(vals=vals), self.assertRaises(UserError):
                self._apply(self.productions, **vals)
        with self.assertRaises(UserError):
            self._apply(self.productions.browse(), update_editor_id=True)
        # Ids of another model's list are not used.
        wizard = self.env['video.production.bulk.update'].with_context(
            active_model='video.idea', active_ids=self.ideas.ids).create({'update_editor_id': True})
        with self.assertRaises(UserError):
            wizard.action_apply()

    def test_companies(self):
        self._apply(self.ideas, mode_company_ids='add', company_ids=[(6, 0, self.wildlife.ids)])
        self.assertEqual(self.ideas[0].company_ids, self.both)
        self._apply(self.ideas, mode_company_ids='remove', company_ids=[(6, 0, self.crafts.ids)])
        self.assertEqual(self.ideas[1].company_ids, self.wildlife)
        # Without companies an idea is everyone's: only on purpose.
        with self.assertRaises(UserError):
            self._apply(self.ideas, mode_company_ids='remove', company_ids=[(6, 0, self.wildlife.ids)])
        self._apply(self.ideas, mode_company_ids='replace')
        self.assertFalse(self.ideas.company_ids)
        # Moving records to a company that isn't switched on.
        self._apply(self.productions, mode_company_ids='replace', company_ids=[(6, 0, self.wildlife.ids)])
        self.assertEqual(self.productions.company_ids, self.wildlife)
        self.assertEqual(self.productions.company_id, self.wildlife)

    def test_shoot_status(self):
        shoots = self._children('video.shoot', name='S', date_start='2027-02-01 09:00:00',
                                date_stop='2027-02-01 10:00:00')
        with self.assertRaises(AccessError):
            self._apply(shoots, update_state=True, state='confirmed')
        self._apply(shoots, self.manager, update_state=True, state='completed')
        self.assertEqual(set(shoots.mapped('state')), {'completed'})
        with self.assertRaises(UserError):
            self._apply(shoots, self.manager, update_state=True, state='cancelled')

    def test_edit_jobs(self):
        jobs = self._children('video.edit.job', name='E', editor_id=self.plain.id, date_deadline='2027-02-01')
        self._apply(jobs, update_state=True, state='review', update_editor_id=True, editor_id=self.bulk.id,
                    update_date_deadline=True, date_deadline='2027-03-01',
                    update_delivery_format=True, delivery_format='4k')
        self.assertEqual(set(jobs.mapped('state')), {'review'})
        self.assertEqual((jobs.editor_id, jobs[0].date_deadline), (self.bulk, date(2027, 3, 1)))
        with self.assertRaises(AccessError):
            self._apply(jobs, update_state=True, state='approved')

    def test_reviews(self):
        reviews = self._children('video.review', name='R')
        with self.assertRaises(UserError):  # no approvers yet
            self._apply(reviews, update_state=True, state='in_review')
        reviews.write({'approver_ids': [(0, 0, {'user_id': self.manager.id})]})
        self._apply(reviews, update_state=True, state='in_review', update_deadline=True, deadline='2027-03-01')
        self.assertEqual(reviews.activity_ids.mapped('date_deadline'), [date(2027, 3, 1)] * 2)
        with self.assertRaises(AccessError):
            self._apply(reviews, update_state=True, state='approved')
        self._apply(reviews, self.manager, update_state=True, state='approved')
        self.assertEqual(set(reviews.mapped('state')), {'approved'})
        self.assertEqual(set(reviews.approver_ids.mapped('status')), {'approved'})
        self._apply(reviews, self.manager, update_state=True, state='pending')
        self.assertEqual(set(reviews.approver_ids.mapped('status')), {'pending'})

    def test_metadata(self):
        platforms = self.env['video.platform'].create([{'name': 'P1'}, {'name': 'P2'}])
        channels = self.env['video.platform.channel'].create([
            {'name': f'C{p.name}', 'platform_id': p.id} for p in platforms])
        playlist = self.env['video.platform.playlist'].create({
            'name': 'L2', 'platform_id': platforms[1].id, 'channel_id': channels[1].id})
        metadata = self._children('video.metadata', youtube_title='T')
        self._apply(metadata, update_allow_comments=True, allow_comments='no', update_made_for_kids=True,
                    made_for_kids='yes', update_language=True, language='fr', update_scheduled_publish_dt=True,
                    scheduled_publish_dt='2027-03-01 08:00:00')
        for record in metadata:
            self.assertEqual((record.allow_comments, record.allow_ratings, record.made_for_kids, record.language),
                             (False, True, True, 'fr'))
            self.assertEqual(record.scheduled_publish_dt, datetime(2027, 3, 1, 8))
        with self.assertRaises(UserError):
            self._apply(metadata, update_allow_comments=True)
        # A playlist brings its channel and platform.
        self._apply(metadata, update_playlist_id=True, playlist_id=playlist.id)
        self.assertEqual((metadata.platform_id, metadata.channel_id), (platforms[1], channels[1]))
        # Another platform drops the channel and playlist that aren't on it.
        self._apply(metadata, update_platform_id=True, platform_id=platforms[0].id)
        self.assertFalse(metadata.channel_id or metadata.playlist_id)
        with self.assertRaises(UserError):
            self._apply(metadata, update_platform_id=True, platform_id=platforms[0].id,
                        update_channel_id=True, channel_id=channels[1].id)

    def test_organisation(self):
        if 'org.division' not in self.env:
            self.skipTest('Organisation Structure is not installed')
        north, south = self.env['org.division'].create([
            {'name': 'North', 'company_id': self.crafts.id}, {'name': 'South', 'company_id': self.crafts.id}])
        unit_n, unit_s = self.env['org.business.unit'].create([
            {'name': 'N1', 'division_id': north.id}, {'name': 'S1', 'division_id': south.id}])
        place = self.env['org.location'].create({'name': 'Shed', 'business_unit_id': unit_n.id})
        team = self.env['org.department'].create({'name': 'Film', 'location_id': place.id})
        for model in MODELS:
            arch = etree.fromstring(self.env[model].get_view(view_type='search')['arch'])
            for level in ('division', 'business_unit', 'location', 'department'):
                self.assertTrue(arch.xpath(f"//field[@name='org_{level}_id']"), (model, level))
                self.assertTrue(arch.xpath(f"//filter[@name='group_org_{level}_id']"), (model, level))
        with Form(self._wizard(self.ideas)) as form:
            form.update_org_department_id = True
            form.org_department_id = team
            self.assertEqual(form.org_division_id, north)
        form.record.action_apply()
        self.assertEqual(self.ideas.org_department_id, team)
        self.assertEqual((self.ideas.org_division_id, self.ideas.org_location_id), (north, place))
        # Only the department.
        self._apply(self.ideas, update_org_department_id=True)
        self.assertFalse(self.ideas.org_department_id)
        self.assertEqual(self.ideas.org_location_id, place)
        # Another division drops the units that aren't in it.
        self._apply(self.ideas, update_org_division_id=True, org_division_id=south.id)
        self.assertEqual(self.ideas.org_division_id, south)
        self.assertFalse(self.ideas.org_business_unit_id or self.ideas.org_location_id)
        self._apply(self.ideas, update_org_business_unit_id=True, org_business_unit_id=unit_s.id)
        # Cleared: with the units under it.
        self._apply(self.ideas, update_org_division_id=True)
        self.assertFalse(self.ideas.org_division_id or self.ideas.org_business_unit_id)
