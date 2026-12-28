from odoo import api, fields, models
from odoo.exceptions import ValidationError


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    vineyard_age_confirmed_at = fields.Datetime(string='Age Confirmed At', readonly=True, copy=False)

    def _vineyard_channel_code(self):
        return 'online' if self.website_id else super()._vineyard_channel_code()

    @api.depends('website_id')
    def _compute_vineyard_channel_id(self):
        return super()._compute_vineyard_channel_id()

    def _vineyard_needs_age_check(self):
        self.ensure_one()
        return self.vineyard_has_wine and not self.vineyard_age_confirmed_at

    def _allow_express_checkout(self):
        return super()._allow_express_checkout() and not self._vineyard_needs_age_check()

    def _check_cart_is_ready_to_be_paid(self):
        if self._vineyard_needs_age_check():
            raise ValidationError(self.env._(
                'Please confirm that you are 18 or over before paying: go back to your cart and choose Checkout.'))
        return super()._check_cart_is_ready_to_be_paid()
