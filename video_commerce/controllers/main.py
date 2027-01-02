"""Tracked links.

/v/<code>            the video with its products
/v/<code>/<product>  on to a product in the video

They are printed in YouTube descriptions for years, so they never end in an error
page: a product that is gone leads to the video, a video that is gone to the shop.
"""
from urllib.parse import quote

from odoo import http
from odoo.http import request


class VideoCommerceController(http.Controller):

    def _open(self, code, product_id=None):
        """The video of ``code`` and the product clicked, counting the click."""
        website = request.website
        video = request.env['video.commerce'].sudo().search(
            [('link_code', '=', code.lower()), ('company_id', '=', website.company_id.id)], limit=1)
        if not video:
            return video, None
        product = video.product_line_ids.product_tmpl_id.filtered(lambda p: p.id == product_id)
        if request.httprequest.method == 'GET' and not request.env['ir.http'].is_a_bot():
            request.env['video.commerce.visit'].sudo()._count_click(video, product)
            video._remember_visitor()
        return video, product

    @http.route('/v/<string:code>', type='http', auth='public', website=True, sitemap=False)
    def video_page(self, code, **kw):
        video, _product = self._open(code)
        if not video:
            return request.redirect('/shop')
        website = request.website
        products = video.with_env(request.env)._website_products(website)
        discount = video._discount_is_valid()
        # With an empty cart Odoo applies the code once something is added.
        after_code = '/shop/cart' if request.cart.order_line else '/shop'
        return request.render('video_commerce.video_page', {
            'video': video,
            'products': products,
            'prices': products._get_sales_prices(website),
            'timestamps': {line.product_tmpl_id.id: line.timestamp for line in video.product_line_ids},
            'discount': video._discount_text() if discount else False,
            'discount_url': f'/coupon/{quote(video.discount_code, safe="")}?r={after_code}' if discount else False,
        })

    @http.route('/v/<string:code>/<int:product_id>', type='http', auth='public', website=True, sitemap=False)
    def video_product(self, code, product_id, **kw):
        video, product = self._open(code, product_id)
        if not video:
            return request.redirect('/shop')
        visible = video.with_env(request.env)._website_products(request.website)
        if product and product.id in visible.ids:
            return request.redirect(product.website_url)
        return request.redirect(video._link_path())
