from odoo import models


class AdvancedAttendance(models.Model):
    _name = 'advanced.attendance'
    _inherit = ['advanced.attendance', 'contractor.company.link.mixin']
