# -*- coding: utf-8 -*-
import base64
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged

PNG = base64.b64encode(base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=='))


@tagged('post_install', '-at_install')
class TestHazard(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.possible = cls.env.ref('hazard_management.likelihood_possible')
        cls.likely = cls.env.ref('hazard_management.likelihood_likely')
        cls.major = cls.env.ref('hazard_management.consequence_major')
        cls.minor = cls.env.ref('hazard_management.consequence_minor')
        cls.employee = new_test_user(
            cls.env, login='hazard_employee', groups='base.group_user,hazard_management.group_hazard_edit_own')
        cls.reporter = new_test_user(
            cls.env, login='hazard_reporter', groups='base.group_user,hazard_management.group_hazard_create_only')
        cls.outsider = new_test_user(cls.env, login='hazard_outsider', groups='base.group_user')
        cls.officer = new_test_user(
            cls.env, login='hazard_officer',
            groups='base.group_user,hazard_management.group_hazard_edit_all,hazard_management.group_hazard_close')

    def _hazard(self, user=None, **vals):
        Hazard = self.env['hazard.report'].with_user(user) if user else self.env['hazard.report']
        return Hazard.create(dict({'name': 'Frayed extension lead'}, **vals))

    def test_reference_and_risk(self):
        hazard = self._hazard(likelihood_id=self.likely.id, consequence_id=self.major.id)
        self.assertTrue(hazard.reference.startswith('HAZ/'))
        self.assertIn(hazard.reference, hazard.display_name)
        self.assertEqual(hazard.risk_score, 16)
        self.assertEqual(hazard.risk_level_id, self.env.ref('hazard_management.risk_level_high'))
        hazard.consequence_id = self.minor
        self.assertEqual(hazard.risk_score, 8)
        self.assertEqual(hazard.risk_level_id, self.env.ref('hazard_management.risk_level_medium'))
        hazard.write({'residual_likelihood_id': self.possible.id, 'residual_consequence_id': self.minor.id})
        self.assertEqual(hazard.residual_risk_score, 6)
        self.assertFalse(self._hazard().risk_level_id)

    def test_assess_needs_rating(self):
        hazard = self._hazard()
        with self.assertRaises(UserError):
            hazard.action_assess()
        hazard.write({'likelihood_id': self.possible.id, 'consequence_id': self.major.id})
        hazard.action_assess()
        self.assertEqual(hazard.state, 'assessed')

    def test_actions_due_by_risk_level(self):
        hazard = self._hazard(likelihood_id=self.likely.id, consequence_id=self.major.id, user_id=self.officer.id)
        actions = hazard._create_hazard_actions([
            {'name': 'Replace the lead', 'description': 'Bin it.', 'priority': '2',
             'control_type_id': self.env.ref('hazard_management.control_type_eliminate').id},
            {'name': 'Tag and test leads', 'days': 0},
        ])
        self.assertEqual(len(actions), 2)
        self.assertEqual(hazard.action_open_count, 2)
        today = fields.Date.context_today(hazard)
        due = {a.name: a for a in hazard.action_ids}
        if 'date_deadline' in due['Replace the lead']._fields and \
                due['Replace the lead']._fields['date_deadline'].type == 'date':
            # Hazards' own actions (without the Actions app).
            self.assertEqual(due['Replace the lead'].date_deadline, today + timedelta(days=7))
            self.assertEqual(due['Tag and test leads'].date_deadline, today)
            self.assertEqual(due['Replace the lead'].user_id, self.officer)

    def test_close_needs_permission_and_done_actions(self):
        hazard = self._hazard(user=self.employee)
        hazard._create_hazard_actions([{'name': 'Replace the lead'}])
        with self.assertRaises(AccessError):
            hazard.with_user(self.employee).action_close()
        with self.assertRaises(UserError):
            hazard.with_user(self.officer).action_close()
        hazard.action_ids.action_done()
        hazard.with_user(self.officer).action_close()
        self.assertEqual(hazard.state, 'closed')
        self.assertTrue(hazard.date_closed)
        hazard.with_user(self.officer).action_reopen()
        self.assertEqual(hazard.state, 'reported')

    def test_permissions(self):
        mine = self._hazard(user=self.employee)
        mine.with_user(self.employee).name = 'Frayed lead by the saw'
        others = self._hazard(user=self.officer)
        with self.assertRaises(AccessError):
            others.with_user(self.employee).read(['name'])
        # Create Only: can report and see it, not change it afterwards.
        reported = self._hazard(user=self.reporter)
        reported.with_user(self.reporter).read(['name'])
        with self.assertRaises(AccessError):
            reported.with_user(self.reporter).name = 'Changed'
        # No permission at all: nothing.
        with self.assertRaises(AccessError):
            self._hazard(user=self.outsider)
        # Deleting needs a delete permission.
        with self.assertRaises(AccessError):
            mine.with_user(self.employee).unlink()

    def test_photo_upload(self):
        hazard = self._hazard(user=self.employee)
        attachment = self.env['ir.attachment'].with_user(self.employee).create({'name': 'lead.png', 'datas': PNG, 'mimetype': 'image/png'})
        wizard = self.env['hazard.photo.upload'].with_user(self.employee).create({
            'hazard_id': hazard.id, 'attachment_ids': [(6, 0, attachment.ids)]})
        wizard.action_upload()
        self.assertEqual(hazard.photo_ids.name, 'lead')
        self.assertTrue(hazard.image_128)
        self.assertFalse(attachment.exists())

    def test_hazard_action_permissions(self):
        """Hazards' own actions have permissions of their own on top of following their hazard."""
        Action = self.env['hazard.action']
        hazard = self._hazard(user=self.officer)
        doer = new_test_user(
            self.env, login='hazard_action_doer', groups='base.group_user,hazard_management.group_hazard_action_edit_own')
        viewer = new_test_user(
            self.env, login='hazard_action_viewer', groups='base.group_user,hazard_management.group_hazard_action_view_all')
        mine = Action.with_user(doer).create({'name': 'Sweep up', 'hazard_id': hazard.id})
        mine.with_user(doer).write({'name': 'Sweep up the swarf'})
        theirs = Action.create({'name': 'Fit a guard', 'hazard_id': hazard.id})
        with self.assertRaises(AccessError):
            theirs.with_user(doer).read(['name'])
        # Assigned to them: theirs to see and work on.
        theirs.user_id = doer
        theirs.with_user(doer).write({'completion_notes': 'Done'})
        # View All: sees every action, changes none, can't see the hazard itself.
        self.assertEqual(Action.with_user(viewer).search([('hazard_id', '=', hazard.id)]), mine | theirs)
        with self.assertRaises(AccessError):
            mine.with_user(viewer).write({'name': 'Changed'})
        with self.assertRaises(AccessError):
            hazard.with_user(viewer).read(['name'])
        # Deleting needs a delete permission.
        with self.assertRaises(AccessError):
            mine.with_user(doer).unlink()
