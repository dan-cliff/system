from odoo import models


class AssetAsset(models.Model):
    _name = 'asset.asset'
    _inherit = ['asset.asset', 'contractor.company.link.mixin']
