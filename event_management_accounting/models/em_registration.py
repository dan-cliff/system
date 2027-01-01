from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

INVOICE_STATES = [
    ('no', 'Nothing to Invoice'),
    ('to_invoice', 'To Invoice'),
    ('invoiced', 'Invoiced'),
    ('paid', 'Paid'),
]


class EmRegistration(models.Model):
    _inherit = 'em.registration'

    em_invoice_ids = fields.One2many('account.move', 'em_registration_id', string='Invoices', readonly=True)
    em_invoice_count = fields.Integer('Invoice Count', compute='_compute_em_invoice_count', compute_sudo=True)
    # Worked out from the invoices, so a fixed list.
    em_invoice_status = fields.Selection(INVOICE_STATES, string='Invoicing', compute='_compute_em_invoice_status',
                                         store=True, compute_sudo=True)

    @api.depends('em_invoice_ids')
    def _compute_em_invoice_count(self):
        for registration in self:
            registration.em_invoice_count = len(registration.em_invoice_ids)

    def _em_live_invoices(self):
        return self.sudo().em_invoice_ids.filtered(
            lambda m: m.move_type == 'out_invoice' and m.state != 'cancel' and m.payment_state != 'reversed')

    @api.depends('state', 'amount_total', 'em_invoice_ids.state', 'em_invoice_ids.payment_state',
                 'em_invoice_ids.move_type', 'line_ids.sale_line_ids.order_id.state')
    def _compute_em_invoice_status(self):
        for registration in self:
            invoices = registration._em_live_invoices()
            if invoices:
                paid = all(m.state == 'posted' and m.payment_state in ('paid', 'in_payment') for m in invoices)
                registration.em_invoice_status = 'paid' if paid else 'invoiced'
            elif (registration.state != 'confirmed' or not registration.amount_total
                    or registration.sale_order_ids.filtered(lambda o: o.state == 'sale')):
                # Online orders are paid, and invoiced, in the shop.
                registration.em_invoice_status = 'no'
            else:
                registration.em_invoice_status = 'to_invoice'

    def _em_invoice_values(self):
        self.ensure_one()
        lines = [Command.create({
            'display_type': 'line_section', 'name': f'{self.event_id.name} – {self.event_id._em_dates_label()}'})]
        for line in self.line_ids:
            product = line._em_option().product_id
            taxes = product.taxes_id._filter_taxes_by_company(self.company_id)
            fiscal_position = self.env['account.fiscal.position'].with_company(
                self.company_id)._get_fiscal_position(self.partner_id)
            lines.append(Command.create({
                'product_id': product.id, 'name': line.name, 'quantity': line.quantity,
                'price_unit': line.price_unit, 'tax_ids': [Command.set(fiscal_position.map_tax(taxes).ids)],
            }))
        return {
            'move_type': 'out_invoice', 'partner_id': self.partner_id.id, 'company_id': self.company_id.id,
            'currency_id': self.currency_id.id, 'invoice_origin': self.name, 'em_registration_id': self.id,
            'em_event_id': self.event_id.id, 'invoice_line_ids': lines,
        }

    def action_em_create_invoice(self):
        """A draft invoice for each registration, made with the user's own
        Accounting rights."""
        self.env['account.move'].check_access('create')
        self.check_access('read')
        values = []
        for registration in self.sudo():
            if registration.state not in ('submitted', 'confirmed'):
                raise UserError(self.env._('%s is not confirmed.', registration.display_name))
            if registration.em_invoice_status in ('invoiced', 'paid') or registration._em_live_invoices():
                raise UserError(self.env._('%s already has an invoice.', registration.display_name))
            if registration.sale_order_ids.filtered(lambda o: o.state == 'sale'):
                raise UserError(self.env._('%s was paid in the online shop.', registration.display_name))
            if not registration.amount_total:
                raise UserError(self.env._('%s has nothing to pay.', registration.display_name))
            registration._em_set_partner()
            values.append(registration._em_invoice_values())
        moves = self.env['account.move']
        for vals in values:
            moves |= self.env['account.move'].with_company(vals['company_id']).create(vals)
        return self._em_open_invoices(moves)

    def _em_open_invoices(self, moves):
        action = {
            'type': 'ir.actions.act_window', 'name': self.env._('Invoices'), 'res_model': 'account.move',
            'view_mode': 'list,form', 'domain': [('id', 'in', moves.ids)],
            'context': {'default_move_type': 'out_invoice'},
        }
        if len(moves) == 1:
            action.update(view_mode='form', views=[(False, 'form')], res_id=moves.id)
        return action

    def action_view_em_invoices(self):
        self.ensure_one()
        return self._em_open_invoices(self.em_invoice_ids)
