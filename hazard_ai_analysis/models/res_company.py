# -*- coding: utf-8 -*-
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    hazard_ai_context = fields.Text(
        string='Workplace Context for the AI',
        help='Told to the AI with every photo analysis, e.g. the kind of business, the work done on site, '
             'the safety rules you follow (e.g. Australian WHS) and anything it should always look out for.',
    )
