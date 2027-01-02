from odoo import models


class RosteringShift(models.Model):
    _name = 'rostering.shift'
    _inherit = ['rostering.shift', 'em.event.link.mixin']
