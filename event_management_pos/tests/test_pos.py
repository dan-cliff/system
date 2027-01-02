from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import new_test_user, tagged

from odoo.addons.event_management.tests.common import EventCase


@tagged('post_install', '-at_install')
class TestPos(EventCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cashier = new_test_user(cls.env, 'cashier', groups='base.group_user,point_of_sale.group_pos_user')
        cls.config = cls.env['pos.config'].create({'name': 'Market Till'})
        cls.session = cls.env['pos.session'].create({'config_id': cls.config.id, 'user_id': cls.cashier.id})
        now = fields.Datetime.now()
        cls.event.write({'date_start': now, 'date_end': now + timedelta(hours=5)})
        cls.later = cls._make_event(date_start=now + timedelta(days=60), date_end=now + timedelta(days=61))

    def test_pick_event_when_opening(self):
        session = self.session.with_user(self.cashier)
        data = session.em_get_events()
        self.assertIn(self.event.id, [event['id'] for event in data['events']])
        self.assertNotIn(self.later.id, [event['id'] for event in data['events']])
        self.assertFalse(data['current'])
        session.em_set_event(self.event.id)
        session.set_opening_control(0, '')
        self.assertEqual(self.session.em_event_id, self.event)
        self.assertEqual(self.event.em_pos_session_count, 1)
        with self.assertRaises(UserError):
            session.em_set_event(self.later.id)
        session.em_set_event(False)
        self.assertFalse(self.session.em_event_id)
