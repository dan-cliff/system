from odoo import models


class RiskAssessment(models.Model):
    _name = 'risk.assessment'
    _inherit = ['risk.assessment', 'contractor.company.link.mixin']
