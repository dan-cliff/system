from odoo import fields
from odoo.http import request, route

from odoo.addons.website_sale.controllers.main import WebsiteSale


class VineyardWebsiteSale(WebsiteSale):

    def _check_cart(self, order_sudo):
        """Customers with wine in their cart confirm their age before checking out."""
        if redirection := super()._check_cart(order_sudo):
            return redirection
        if order_sudo._vineyard_needs_age_check():
            return request.redirect('/shop/age')

    @route('/shop/age', type='http', auth='public', methods=['GET'], website=True, sitemap=False)
    def vineyard_age(self, **post):
        order_sudo = request.cart
        if not order_sudo or not order_sudo._vineyard_needs_age_check():
            return request.redirect('/shop/checkout')
        return request.render('vineyard_website_sale.age_check', {
            'licence': order_sudo.company_id.vineyard_liquor_licence,
            'error': post.get('error'),
        })

    @route('/shop/age/confirm', type='http', auth='public', methods=['POST'], website=True, sitemap=False)
    def vineyard_age_confirm(self, over_18=None, **post):
        order_sudo = request.cart
        if not order_sudo:
            return request.redirect('/shop')
        if not over_18:
            return request.redirect('/shop/age?error=1')
        order_sudo.vineyard_age_confirmed_at = fields.Datetime.now()
        return request.redirect('/shop/checkout')
