from odoo import models


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    def _compute_presence_icon(self):
        # Time Off's own bridge sets the working location again after Travel.
        super()._compute_presence_icon()
        self._show_travelling()
