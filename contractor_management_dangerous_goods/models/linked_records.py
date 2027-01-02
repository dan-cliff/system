from odoo import models


class DgChemical(models.Model):
    _name = 'dg.chemical'
    _inherit = ['dg.chemical', 'contractor.company.link.mixin']


class DgAsbestos(models.Model):
    _name = 'dg.asbestos'
    _inherit = ['dg.asbestos', 'contractor.company.link.mixin']
