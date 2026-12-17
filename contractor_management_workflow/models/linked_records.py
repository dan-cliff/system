from odoo import models


class WfAutomation(models.Model):
    _name = 'wf.automation'
    _inherit = ['wf.automation', 'contractor.company.link.mixin']
