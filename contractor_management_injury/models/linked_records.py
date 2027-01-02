from odoo import models


class InjuryRtwCase(models.Model):
    _name = 'injury.rtw.case'
    _inherit = ['injury.rtw.case', 'contractor.company.link.mixin']
