# -*- coding: utf-8 -*-
from odoo import fields, models


class HazardReport(models.Model):
    _inherit = 'hazard.report'

    analysis_id = fields.Many2one(
        'hazard.photo.analysis', string='Raised From', ondelete='set null', index='btree_not_null',
        readonly=True, copy=False, help='The AI photo analysis this hazard was raised from.')
