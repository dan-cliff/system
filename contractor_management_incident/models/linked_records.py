from odoo import models


class IncidentReport(models.Model):
    _name = 'incident.report'
    _inherit = ['incident.report', 'contractor.company.link.mixin']
