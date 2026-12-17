from odoo import models


class AdvancedProject(models.Model):
    _name = 'advanced.project'
    _inherit = ['advanced.project', 'contractor.company.link.mixin']


class AdvancedProjectTask(models.Model):
    _name = 'advanced.project.task'
    _inherit = ['advanced.project.task', 'contractor.company.link.mixin']
