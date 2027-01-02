from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    vineyard_litres_per_tonne = fields.Float(related='company_id.vineyard_litres_per_tonne', readonly=False)
