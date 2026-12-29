from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class TravelBooking(models.Model):
    """Flights go from airport to airport. ``origin`` and ``destination`` keep the
    place as text ("Sydney (SYD)"), which the Approval Rules, lists and the portal
    read, and which hotels and cars still use."""
    _inherit = 'travel.booking'

    origin_country_id = fields.Many2one(
        compute='_compute_origin_country_id', store=True, readonly=False,
        help='The country the flight leaves from.')
    origin_airport_id = fields.Many2one(
        'travel.airport', string='From Airport', compute='_compute_airports', store=True, readonly=False,
        ondelete='restrict', help='The airports of the From Country. Search by code, name or city.')
    airport_id = fields.Many2one(
        'travel.airport', string='Destination Airport', compute='_compute_airports', store=True, readonly=False,
        ondelete='restrict', help='The airports of the Destination Country. Search by code, name or city.')
    use_airports = fields.Boolean(compute='_compute_use_airports')

    @api.depends('booking_type')
    def _compute_use_airports(self):
        """Flights ask for airports, unless none are loaded (yet): then they ask
        for the places as text, so trips can still be requested."""
        loaded = bool(self.env['travel.airport'].sudo().search_count([('iata_code', '!=', False)], limit=1))
        for booking in self:
            booking.use_airports = loaded and booking.booking_type == 'flight'

    @api.depends('booking_type')
    def _compute_origin_country_id(self):
        """Flights leave from the traveller's home country unless changed."""
        for booking in self:
            if booking.booking_type != 'flight':
                booking.origin_country_id = False
            elif not booking.origin_country_id:
                traveller = booking.trip_id._travellers()[:1]
                booking.origin_country_id = (
                    traveller.address_id.country_id or traveller.company_id.country_id
                    or booking.trip_id.company_id.country_id or self.env.company.country_id)

    @api.depends('booking_type', 'origin_country_id', 'country_id')
    def _compute_airports(self):
        """Another country: its airport has to be chosen again."""
        for booking in self:
            flight = booking.booking_type == 'flight'
            for name, country in (('origin_airport_id', booking.origin_country_id), ('airport_id', booking.country_id)):
                if booking[name] and not (flight and booking[name].country_id == country):
                    booking[name] = False

    @api.constrains('origin_airport_id', 'origin_country_id', 'airport_id', 'country_id')
    def _check_airport_countries(self):
        for booking in self:
            for airport, country in ((booking.origin_airport_id, booking.origin_country_id),
                                     (booking.airport_id, booking.country_id)):
                if airport and airport.country_id != country:
                    raise ValidationError(_('%(airport)s is not in %(country)s.', airport=airport.display_name,
                                            country=country.name or _('the country of the booking')))

    @api.onchange('origin_airport_id', 'airport_id')
    def _onchange_airports(self):
        for name, place in self._airport_places().items():
            self[name] = place

    @api.onchange('booking_type')
    def _onchange_booking_type(self):
        if self.booking_type != 'flight' and self.trip_id.destination:
            # Not the airport's text, which the default airport filled in.
            self.destination = self.trip_id.destination

    def _airport_places(self):
        self.ensure_one()
        return {
            name: airport._place() for name, airport in (
                ('origin', self.origin_airport_id), ('destination', self.airport_id)) if airport}

    @api.model_create_multi
    def create(self, vals_list):
        Airport = self.env['travel.airport']
        for vals in vals_list:
            for field, name in (('origin', 'origin_airport_id'), ('destination', 'airport_id')):
                if vals.get(name):
                    vals[field] = Airport.browse(vals[name])._place()
        return super().create(vals_list)

    def write(self, vals):
        for field, name in (('origin', 'origin_airport_id'), ('destination', 'airport_id')):
            if vals.get(name):
                vals = {**vals, field: self.env['travel.airport'].browse(vals[name])._place()}
        return super().write(vals)
