from odoo import models


class PurchaseOrder(models.Model):
    _name = 'purchase.order'
    _inherit = ['purchase.order', 'contractor.company.link.mixin']
    _contractor_partner_field = 'partner_id'
