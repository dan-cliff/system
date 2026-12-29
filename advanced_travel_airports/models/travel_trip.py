from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class TravelTrip(models.Model):
    _inherit = 'travel.trip'

    airport_id = fields.Many2one(
        'travel.airport', string='Destination Airport', compute='_compute_airport_id', store=True, readonly=False,
        index='btree_not_null', ondelete='restrict', tracking=True,
        help='The airports of the destination country. Search by code, name or city.')

    @api.depends('country_id')
    def _compute_airport_id(self):
        """Another country: its airport has to be chosen again."""
        for trip in self:
            if trip.airport_id and trip.airport_id.country_id != trip.country_id:
                trip.airport_id = False

    @api.constrains('airport_id', 'country_id')
    def _check_airport_country(self):
        for trip in self:
            if trip.airport_id and trip.airport_id.country_id != trip.country_id:
                raise ValidationError(_('%(airport)s is not in %(country)s.', airport=trip.airport_id.display_name,
                                        country=trip.country_id.name))

    def write(self, vals):
        # Part of what was approved, like the destination.
        if 'airport_id' in vals and not self.env.su:
            self._check_editable()
        return super().write(vals)
