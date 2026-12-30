# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    hazard_default_user_id = fields.Many2one(related='company_id.hazard_default_user_id', readonly=False)
