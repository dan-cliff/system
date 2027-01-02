from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    vineyard_litres_per_tonne = fields.Float(
        string='Wine per Tonne (L)', default=650, digits=(12, 0),
        help='Used to estimate how much wine a load of grapes makes.')
