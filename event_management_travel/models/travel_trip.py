from odoo import fields, models


class TravelTrip(models.Model):
    _name = 'travel.trip'
    _inherit = ['travel.trip', 'em.event.link.mixin']


class TravelBooking(models.Model):
    _inherit = 'travel.booking'

    em_event_id = fields.Many2one(related='trip_id.em_event_id', store=True, index='btree_not_null')
