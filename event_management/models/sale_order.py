from odoo import api, fields, models
from odoo.exceptions import ValidationError


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _em_registrations(self):
        return self.sudo().order_line.em_registration_line_id.registration_id

    def _em_add_registration(self, registration):
        """Put a registration's paid items in the cart."""
        self.ensure_one()
        for line in registration.line_ids.filtered(lambda l: not l.currency_id.is_zero(l.price_total)):
            self._cart_add(product_id=line._em_option().product_id.id, quantity=line.quantity,
                           em_registration_line_id=line.id)

    def _cart_find_product_line(self, *args, em_registration_line_id=False, **kwargs):
        # Each registration keeps its own lines, whatever their product.
        lines = super()._cart_find_product_line(*args, em_registration_line_id=em_registration_line_id, **kwargs)
        return lines.filtered(lambda line: line.em_registration_line_id.id == em_registration_line_id)

    def _prepare_order_line_values(self, product_id, *args, em_registration_line_id=False, **kwargs):
        values = super()._prepare_order_line_values(
            product_id, *args, em_registration_line_id=em_registration_line_id, **kwargs)
        if em_registration_line_id:
            values['em_registration_line_id'] = em_registration_line_id
        return values

    def _verify_updated_quantity(self, order_line, product_id, new_qty, uom_id, **kwargs):
        new_qty, warning = super()._verify_updated_quantity(order_line, product_id, new_qty, uom_id, **kwargs)
        if order_line.em_registration_line_id and new_qty != order_line.product_uom_qty:
            return order_line.product_uom_qty, self.env._(
                'To change the quantity, remove this from your cart and register again.')
        return new_qty, warning

    def _check_cart_is_ready_to_be_paid(self):
        registrations = self._em_registrations()
        gone = registrations.filtered(lambda r: r.state != 'pending')
        if gone:
            raise ValidationError(self.env._(
                'The time to pay for %s has run out. Remove it from your cart and register again.',
                ', '.join(gone.event_id.mapped('name'))))
        # They are paying now: keep their places while they do.
        registrations._em_extend_hold()
        return super()._check_cart_is_ready_to_be_paid()

    def _action_confirm(self):
        result = super()._action_confirm()
        self._em_registrations().filtered(lambda r: r.state != 'confirmed')._em_confirm()
        return result

    def _action_cancel(self):
        registrations = self._em_registrations()
        result = super()._action_cancel()
        registrations.filtered(
            lambda r: all(order.state == 'cancel' for order in r.sale_order_ids))._em_cancel()
        return result


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    em_registration_line_id = fields.Many2one(
        'em.registration.line', string='Event Registration', index='btree_not_null', ondelete='set null',
        copy=False, readonly=True)

    def _get_display_price(self):
        line = self.sudo().em_registration_line_id
        if line:
            return self._convert_to_sol_currency(line.price_unit, line.currency_id)
        return super()._get_display_price()

    @api.depends('em_registration_line_id')
    def _compute_price_unit(self):
        super()._compute_price_unit()

    @api.depends('em_registration_line_id')
    def _compute_name(self):
        super()._compute_name()

    def _get_sale_order_line_multiline_description_sale(self):
        line = self.sudo().em_registration_line_id
        if line:
            event = line.event_id
            return f'{event.name} – {line.name}\n{event._em_dates_label()}'
        return super()._get_sale_order_line_multiline_description_sale()

    @api.depends('em_registration_line_id')
    def _compute_name_short(self):
        super()._compute_name_short()
        for order_line in self:
            line = order_line.sudo().em_registration_line_id
            if line:
                order_line.name_short = f'{line.event_id.name} – {line.name}'

    def _is_reorder_allowed(self):
        return not self.em_registration_line_id and super()._is_reorder_allowed()

    def unlink(self):
        lines = self.env['em.registration.line'].sudo()
        if not self.env.context.get('em_keep_registration'):
            lines = self.sudo().filtered(lambda line: line.order_id.state in ('draft', 'sent')).em_registration_line_id
        result = super().unlink()
        lines._em_removed_from_cart()
        return result
