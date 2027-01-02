from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from odoo.addons.event_management.tests.common import EventCase


@tagged('post_install', '-at_install')
class TestAccounting(EventCase):

    def _vendor(self):
        registration = self._register('vendor', {self.stall: 2, self.cabin: 1}, business_name='Kim Crafts')
        registration.action_confirm()
        return registration

    def test_invoice(self):
        registration = self._vendor()
        self.assertEqual(registration.em_invoice_status, 'to_invoice')
        invoice = self.env['account.move'].browse(registration.action_em_create_invoice()['res_id'])
        self.assertEqual((invoice.state, invoice.amount_total), ('draft', 200))
        self.assertEqual(invoice.partner_id, registration.partner_id)
        self.assertEqual((invoice.em_registration_id, invoice.em_event_id), (registration, self.event))
        self.assertEqual(registration.em_invoice_status, 'invoiced')
        self.assertEqual(self.event.em_invoice_count, 1)
        with self.assertRaises(UserError):
            registration.action_em_create_invoice()
        invoice.action_post()
        self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=invoice.ids).create({})._create_payments()
        self.assertEqual(registration.em_invoice_status, 'paid')

    def test_cancelled_invoice_can_be_made_again(self):
        registration = self._vendor()
        registration.action_em_create_invoice()
        registration.em_invoice_ids.button_cancel()
        self.assertEqual(registration.em_invoice_status, 'to_invoice')
        registration.action_em_create_invoice()
        self.assertEqual(registration.em_invoice_count, 2)

    def test_online_order(self):
        registration = self._register(items={self.paid: 1})
        partner = self.env['res.partner'].create({'name': 'Payer'})
        order = self.env['sale.order'].create({'partner_id': partner.id, 'website_id': self.website.id})
        order._em_add_registration(registration)
        order.action_confirm()
        self.assertEqual(registration.em_invoice_status, 'no')
        with self.assertRaises(UserError):
            registration.action_em_create_invoice()
        invoice = order._create_invoices()
        self.assertEqual(invoice.em_registration_id, registration)
        self.assertEqual(invoice.em_event_id, self.event)

    def test_needs_accounting_rights(self):
        with self.assertRaises(AccessError):
            self._vendor().with_user(self._user('u', 'registration_edit_all')).action_em_create_invoice()
