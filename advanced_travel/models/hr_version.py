from odoo import fields, models


class HrVersion(models.Model):
    _inherit = 'hr.version'

    employee_type = fields.Selection(
        selection_add=[('volunteer', 'Volunteer')], ondelete={'volunteer': 'set default'})
