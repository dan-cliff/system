from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    vineyard_liquor_licence = fields.Char(related='company_id.vineyard_liquor_licence', readonly=False)
