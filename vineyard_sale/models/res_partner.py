from odoo import fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    vineyard_reseller = fields.Boolean(string='Wine Reseller', help='Buys wine to sell on, e.g. a bottle shop or restaurant.')
    vineyard_liquor_licence = fields.Char(string='Liquor Licence Number')
