from odoo import models


class AccountMove(models.Model):
    _name = 'account.move'
    _inherit = ['account.move', 'contractor.company.link.mixin']
    _contractor_partner_field = 'partner_id'
