from odoo import models


class EmRegistration(models.Model):
    _name = 'em.registration'
    _inherit = ['em.registration', 'advanced.accounts.mixin']
