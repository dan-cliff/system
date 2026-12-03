# -*- coding: utf-8 -*-
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    hazard_default_user_id = fields.Many2one(
        'res.users', string='Default Hazard Responsible', domain=[('share', '=', False)],
        help='Made Responsible for new hazards, and assigned the actions raised for them, '
             'unless someone else is chosen.',
    )
