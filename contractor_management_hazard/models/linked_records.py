from odoo import models


class HazardReport(models.Model):
    _name = 'hazard.report'
    _inherit = ['hazard.report', 'contractor.company.link.mixin']
