from odoo import models


class VideoProduction(models.Model):
    _name = 'video.production'
    _inherit = ['video.production', 'contractor.company.link.mixin']
