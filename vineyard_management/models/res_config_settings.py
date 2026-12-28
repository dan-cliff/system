from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    vineyard_season_month = fields.Selection(
        related='company_id.vineyard_season_month', readonly=False, required=True)
