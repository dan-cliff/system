from collections import defaultdict

from odoo import api, fields, models


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    vineyard_has_wine = fields.Boolean(
        string='Has Wine', compute='_compute_vineyard_has_wine', search='_search_vineyard_has_wine', compute_sudo=True)
    vineyard_channel_id = fields.Many2one(
        'vineyard.sales.channel', string='Wine Sales Channel', index=True, ondelete='restrict',
        compute='_compute_vineyard_channel_id', store=True, readonly=False, precompute=True, compute_sudo=True,
        help='Whose allocation the wine on this order comes from.')
    vineyard_warning = fields.Char(compute='_compute_vineyard_warning', compute_sudo=True)

    @api.depends('order_line.product_id.vineyard_wine_ids')
    def _compute_vineyard_has_wine(self):
        for order in self:
            order.vineyard_has_wine = bool(order.order_line.product_id.vineyard_wine_ids)

    def _search_vineyard_has_wine(self, operator, value):
        if operator != 'in':
            return NotImplemented
        products = self.env['vineyard.wine'].sudo().with_context(active_test=False).search(
            [('bottle_product_id', '!=', False)]).bottle_product_id
        return [('order_line.product_id', 'in', products.ids)]

    def _vineyard_channel_code(self):
        self.ensure_one()
        return 'reseller' if self.partner_id.commercial_partner_id.vineyard_reseller else 'direct'

    @api.depends('partner_id')
    def _compute_vineyard_channel_id(self):
        channels = {
            channel.code: channel for channel in self.env['vineyard.sales.channel'].with_context(
                active_test=False).search([('code', '!=', False)])}
        for order in self:
            order.vineyard_channel_id = channels.get(order._vineyard_channel_code(), False)

    @api.depends('vineyard_channel_id', 'partner_id', 'state', 'order_line.product_id', 'order_line.product_uom_qty',
                 'order_line.product_uom_id')
    def _compute_vineyard_warning(self):
        for order in self:
            messages = []
            if order.state in ('draft', 'sent') and order.vineyard_has_wine:
                partner = order.partner_id.commercial_partner_id
                if partner.vineyard_reseller and not partner.vineyard_liquor_licence:
                    messages.append(self.env._('%s has no liquor licence number yet.', partner.display_name))
                ordered = defaultdict(float)
                for line in order.order_line.filtered(lambda l: l.product_id.vineyard_wine_ids):
                    ordered[line.product_id.vineyard_wine_ids[:1]] += line.product_uom_id._compute_quantity(
                        line.product_uom_qty, line.product_id.uom_id)
                for wine, bottles in ordered.items():
                    allocation = wine.allocation_ids.filtered(lambda a: a.channel_id == order.vineyard_channel_id)
                    if allocation.bottles and bottles > allocation.remaining:
                        messages.append(self.env._(
                            '%(wine)s: %(channel)s has %(left)d bottles left of its allocation.',
                            wine=wine.display_name, channel=allocation.channel_id.name,
                            left=max(allocation.remaining, 0)))
            order.vineyard_warning = ' '.join(messages)
