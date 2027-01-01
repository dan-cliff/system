from datetime import timedelta

from odoo import fields
from odoo.tests import TransactionCase, new_test_user


class EventCase(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.tz = 'Australia/Melbourne'
        cls.website = cls.env['website'].search([('company_id', '=', cls.env.company.id)], limit=1)
        Type = cls.env['em.event.type']
        cls.type_all = Type.create({
            'name': 'Everything', 'show_attendees': True, 'show_vendors': True, 'show_accommodation': True,
            'vendor_online_purchase': False})
        cls.type_plain = Type.create({'name': 'Plain', 'show_attendees': False})
        for xmlid in ('ticket', 'stall', 'accommodation'):
            cls.env.ref(f'event_management.product_event_{xmlid}').taxes_id = False
        cls.event = cls._make_event()
        cls.free, cls.paid = cls.event.ticket_ids
        cls.stall = cls.event.stall_ids
        cls.cabin = cls.event.accommodation_ids

    @classmethod
    def _make_event(cls, **values):
        start = fields.Datetime.now().replace(minute=0, second=0) + timedelta(days=30)
        return cls.env['em.event'].create({
            'name': 'Spring Market', 'type_id': cls.type_all.id, 'tz': 'Australia/Melbourne',
            'date_start': start, 'date_end': start + timedelta(hours=6),
            'state': 'confirmed', 'is_published': True,
            'ticket_ids': [
                fields.Command.create({'name': 'Child', 'price': 0, 'sequence': 1}),
                fields.Command.create({'name': 'Adult', 'price': 20, 'quantity': 5, 'sequence': 2}),
            ],
            'stall_ids': [fields.Command.create({'name': 'Standard', 'price': 50, 'quantity': 2})],
            'accommodation_ids': [fields.Command.create({'name': 'Cabin', 'price': 100, 'quantity': 1})],
            **values,
        })

    @classmethod
    def _user(cls, login, *groups):
        return new_test_user(cls.env, login, groups=','.join(
            ['base.group_user'] + [f'event_management.group_em_{group}' for group in groups]))

    def _register(self, kind='attendee', items=None, event=None, people=None, **contact):
        return self.env['em.registration']._em_register(
            event or self.event, kind,
            {'contact_name': 'Sam Lee', 'email': 'sam@example.com', **contact}, items or {self.free: 1}, people)
