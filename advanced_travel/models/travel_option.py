from odoo import fields, models


class TravelPurpose(models.Model):
    _name = 'travel.purpose'
    _description = 'Travel Purpose'
    _order = 'sequence, name, id'

    name = fields.Char(string='Purpose', required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)


class TravelCabinClass(models.Model):
    _name = 'travel.cabin.class'
    _description = 'Cabin Class'
    _order = 'sequence, id'

    name = fields.Char(string='Cabin Class', required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    is_upgrade = fields.Boolean(
        string='Counts as an Upgrade',
        help='Flights in this cabin match the Approval Rules for upgrades.')
