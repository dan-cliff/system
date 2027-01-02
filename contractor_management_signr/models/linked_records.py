from odoo import models


class SignrRequest(models.Model):
    _name = 'signr.request'
    _inherit = ['signr.request', 'contractor.company.link.mixin']
