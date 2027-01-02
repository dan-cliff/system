# -*- coding: utf-8 -*-
from odoo import fields, models


class HazardPhoto(models.Model):
    _name = 'hazard.photo'
    _description = 'Hazard Photo'
    _inherit = ['image.mixin']
    _order = 'hazard_id, sequence, id'

    hazard_id = fields.Many2one('hazard.report', string='Hazard', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='hazard_id.company_id', store=True)
    name = fields.Char(string='Caption')
    sequence = fields.Integer(default=10)
    image_1920 = fields.Image(required=True)
    date_taken = fields.Datetime(string='Taken At', default=fields.Datetime.now)
