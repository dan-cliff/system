from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, tagged

from .common import EventCase


@tagged('post_install', '-at_install')
class TestRegistration(EventCase):

    def _order(self, registration):
        """What the website does: put the registration in a cart."""
        partner = self.env['res.partner'].create({'name': 'Payer', 'email': 'payer@example.com'})
        order = self.env['sale.order'].create({'partner_id': partner.id, 'website_id': self.website.id})
        order._em_add_registration(registration)
        return order

    def _mails(self, registration):
        return self.env['mail.mail'].sudo().search(
            [('model', '=', 'em.registration'), ('res_id', '=', registration.id)])

    def test_free_registration_is_confirmed_with_tickets(self):
        registration = self._register(items={self.free: 2}, people={self.free: [{'name': 'Kim'}]})
        self.assertEqual(registration.state, 'confirmed')
        self.assertEqual(sorted(registration.attendee_ids.mapped('name')), ['Kim', 'Sam Lee'])
        self.assertEqual(len(set(registration.attendee_ids.mapped('barcode'))), 2)
        self.assertEqual(registration.partner_id.email, 'sam@example.com')
        mail = self._mails(registration)
        self.assertEqual(mail.email_to, 'sam@example.com')
        for barcode in registration.attendee_ids.mapped('barcode'):
            self.assertIn(barcode, mail.body_html)

    def test_help_contact_in_the_email(self):
        self.event.write({'help_email': 'help@example.com', 'help_url': 'https://example.com/help'})
        body = self._mails(self._register()).body_html
        self.assertIn('help@example.com', body)
        self.assertIn('https://example.com/help', body)

    def test_paid_registration_is_confirmed_by_its_order(self):
        registration = self._register(items={self.paid: 2, self.free: 1, self.cabin: 1})
        self.assertEqual(registration.state, 'pending')
        self.assertEqual(registration.amount_total, 140)
        order = self._order(registration)
        self.assertEqual(sorted(order.order_line.mapped('price_total')), [40, 100])
        self.assertIn('Spring Market – Adult', ' '.join(order.order_line.mapped('name')))
        self.assertFalse(self._mails(registration))
        order.action_confirm()
        self.assertEqual(registration.state, 'confirmed')
        self.assertEqual(registration.attendee_count, 3)
        self.assertEqual(registration.sale_order_ids, order)
        self.assertTrue(self._mails(registration))
        self.assertEqual(self.event.amount_registrations, 140)

    def test_two_registrations_stay_apart_in_a_cart(self):
        first, second = self._register(items={self.paid: 1}), self._register(items={self.paid: 2})
        order = self._order(first)
        order._em_add_registration(second)
        self.assertEqual(len(order.order_line), 2)
        order.order_line[0].unlink()
        self.assertEqual((first.state, second.state), ('cancelled', 'pending'))

    def test_cart_quantity_cannot_change(self):
        order = self._order(self._register(items={self.paid: 1}))
        order._cart_update_line_quantity(order.order_line.id, 4)
        self.assertEqual(order.order_line.product_uom_qty, 1)
        order._cart_update_line_quantity(order.order_line.id, 0)
        self.assertFalse(order.order_line)

    def test_unpaid_places_are_released(self):
        registration = self._register(items={self.paid: 5})
        order = self._order(registration)
        self.paid.invalidate_recordset()
        self.assertTrue(self.paid.is_sold_out)
        with self.assertRaises(UserError):
            self._register(items={self.paid: 1})
        self.env['em.registration']._cron_release_unpaid()
        self.assertEqual(registration.state, 'pending', 'still held')
        registration.hold_until = fields.Datetime.now() - timedelta(minutes=1)
        self.env['em.registration']._cron_release_unpaid()
        self.assertEqual(registration.state, 'cancelled')
        self.assertFalse(order.order_line)
        self.paid.invalidate_recordset()
        self.assertFalse(self.paid.is_sold_out)

    def test_cancelled_while_in_cart_cannot_be_paid(self):
        registration = self._register(items={self.paid: 1})
        order = self._order(registration)
        registration.state = 'cancelled'
        with self.assertRaises(ValidationError):
            order._check_cart_is_ready_to_be_paid()

    def test_order_cancelled(self):
        registration = self._register(items={self.paid: 1})
        order = self._order(registration)
        order.action_confirm()
        order._action_cancel()
        self.assertEqual(registration.state, 'cancelled')

    def test_event_maximum(self):
        self.event.max_attendees = 3
        self._register(items={self.free: 2})
        with self.assertRaises(UserError):
            self._register(items={self.free: 2})
        self._register(items={self.free: 1})

    def test_closed(self):
        self.event.registration_end = fields.Datetime.now() - timedelta(hours=1)
        with self.assertRaises(UserError):
            self._register()

    def test_option_of_another_event(self):
        other = self._make_event()
        with self.assertRaises(UserError):
            self._register(items={other.ticket_ids[0]: 1})

    def test_vendor_waits_for_us(self):
        registration = self._register('vendor', {self.stall: 1, self.cabin: 1}, business_name='Kim Crafts')
        self.assertEqual(registration.state, 'submitted')
        self.assertFalse(registration.attendee_ids)
        self.assertEqual(registration.activity_ids.user_id, self.event.user_id)
        self.assertEqual(self.event.vendor_waiting_count, 1)
        registration.action_confirm()
        self.assertEqual(registration.state, 'confirmed')
        self.assertEqual(registration.attendee_count, 1)
        self.assertEqual(registration.partner_id.parent_id.name, 'Kim Crafts')

    def test_vendor_pays_online(self):
        self.event.vendor_online_purchase = True
        registration = self._register('vendor', {self.stall: 1}, business_name='Kim Crafts')
        self.assertEqual(registration.state, 'pending')
        self._order(registration).action_confirm()
        self.assertEqual(registration.state, 'confirmed')

    def test_vendor_declined(self):
        registration = self._register('vendor', {self.stall: 2}, business_name='Kim Crafts')
        action = registration.action_decline()
        wizard = self.env['em.registration.decline.wizard'].with_context(action['context']).create({'reason': 'Full'})
        wizard.action_decline()
        self.assertEqual(registration.state, 'declined')
        self.assertIn('Full', self._mails(registration).sorted('id')[-1].body_html)
        self.stall.invalidate_recordset()
        self.assertEqual(self.stall.remaining, 2)

    def test_added_in_the_backend(self):
        with Form(self.env['em.registration'].with_context(default_kind='attendee')) as form:
            form.event_id = self.event
            form.contact_name = 'Phone Booking'
            with form.line_ids.new() as line:
                line.ticket_id = self.paid
                line.quantity = 2
        registration = form.save()
        self.assertEqual(registration.amount_total, 40)
        registration.action_confirm()
        self.assertEqual(registration.attendee_count, 2)
        registration.action_cancel()
        registration.action_reset()
        registration.line_ids.quantity = 1
        registration.action_confirm()
        self.assertEqual(registration.attendee_count, 1)

    def test_check_in(self):
        attendee = self._register().attendee_ids
        attendee.action_check_in()
        first = attendee.checked_in_date
        self.assertTrue(first)
        attendee.action_check_in()
        self.assertEqual(attendee.checked_in_date, first)
        self.assertEqual(self.event.checked_in_count, 1)
        attendee.action_undo_check_in()
        self.assertFalse(attendee.is_checked_in)

    def test_reminder_sent_once(self):
        registration = self._register()
        registration.confirmed_date = fields.Datetime.now() - timedelta(days=3)
        self.event.date_start = fields.Datetime.now() + timedelta(days=1)
        before = len(self._mails(registration))
        self.env['em.registration']._cron_send_reminders()
        self.env['em.registration']._cron_send_reminders()
        self.assertEqual(len(self._mails(registration)), before + 1)

    def test_active_registration_is_not_deleted(self):
        with self.assertRaises(UserError):
            self._register().unlink()

    def test_message_to_all(self):
        self._register()
        self._register(email='kim@example.com')
        action = self.event.action_email_registrations()
        composer = self.env['mail.compose.message'].with_context(action['context']).create({})
        composer._action_send_mail()
        sent = self.env['mail.mail'].sudo().search([('subject', '=', 'Spring Market')])
        self.assertEqual(len(sent), 2)
