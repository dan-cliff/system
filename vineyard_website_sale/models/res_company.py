from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    vineyard_liquor_licence = fields.Char(string='Our Liquor Licence Number')
