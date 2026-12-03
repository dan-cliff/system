# -*- coding: utf-8 -*-
from odoo import api, fields, models

from . import hazard_ai


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    hazard_ai_context = fields.Text(related='company_id.hazard_ai_context', readonly=False)
    hazard_ai_available = fields.Boolean(compute='_compute_hazard_ai')
    hazard_ai_provider = fields.Char(compute='_compute_hazard_ai')

    @api.depends('company_id')
    def _compute_hazard_ai(self):
        available = hazard_ai.ai_available(self.env)
        provider = hazard_ai.provider_label(self.env)
        for settings in self:
            settings.hazard_ai_available = available
            settings.hazard_ai_provider = provider if available else False
