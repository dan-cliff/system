from odoo import models


class ChecklistChecklist(models.Model):
    _name = 'checklist.checklist'
    _inherit = ['checklist.checklist', 'contractor.company.link.mixin']
