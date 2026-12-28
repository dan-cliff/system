from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

# Fixed list: each type has its own fields and Sabre calls (CLAUDE.md > Choice fields).
BOOKING_TYPES = [('flight', 'Flight'), ('hotel', 'Hotel'), ('car', 'Car')]


class TravelBooking(models.Model):
    """A flight, hotel or car a trip needs."""
    _name = 'travel.booking'
    _description = 'Travel Booking'
    _order = 'trip_id, date_from, id'

    trip_id = fields.Many2one('travel.trip', string='Trip', required=True, index=True, ondelete='cascade')
    company_id = fields.Many2one(related='trip_id.company_id', store=True, index=True)
    currency_id = fields.Many2one(related='trip_id.currency_id')
    booking_type = fields.Selection(BOOKING_TYPES, string='Type', required=True, default='flight')
    origin = fields.Char(string='From', help='Where the flight leaves from.')
    origin_country_id = fields.Many2one('res.country', string='From Country',
                                        help="Leave empty when it is the traveller's home country.")
    destination = fields.Char(string='Destination', required=True)
    country_id = fields.Many2one('res.country', string='Destination Country', required=True)
    date_from = fields.Date(string='Start Date', required=True,
                            help='Departure, check-in or pick-up.')
    date_to = fields.Date(string='End Date',
                          help='Return flight, check-out or drop-off. Leave empty for a one-way flight.')
    cabin_class_id = fields.Many2one(
        'travel.cabin.class', string='Cabin Class', compute='_compute_cabin_class_id',
        store=True, readonly=False, precompute=True)
    estimated_cost = fields.Monetary(string='Estimated Cost', help='For all travellers together.')
    note = fields.Char(string='Preferences', help='E.g. morning flight, twin room, automatic car.')

    @api.depends('booking_type')
    def _compute_cabin_class_id(self):
        standard = self.env['travel.cabin.class'].search([('is_upgrade', '=', False)], limit=1)
        for booking in self:
            if booking.booking_type != 'flight':
                booking.cabin_class_id = False
            elif not booking.cabin_class_id:
                booking.cabin_class_id = standard

    @api.depends('booking_type', 'destination')
    def _compute_display_name(self):
        types = dict(self._fields['booking_type']._description_selection(self.env))
        for booking in self:
            booking.display_name = _('%(type)s: %(place)s', type=types.get(booking.booking_type, ''),
                                     place=booking.destination or '')

    @api.constrains('estimated_cost')
    def _check_cost(self):
        if any(booking.estimated_cost < 0 for booking in self):
            raise ValidationError(_('An estimated cost cannot be negative.'))

    @api.constrains('booking_type', 'cabin_class_id')
    def _check_cabin_class(self):
        if any(b.booking_type == 'flight' and not b.cabin_class_id for b in self):
            raise ValidationError(_('Choose the cabin class of each flight.'))

    @api.constrains('date_from', 'date_to', 'booking_type')
    def _check_booking_dates(self):
        for booking in self:
            if booking.date_to and booking.date_to < booking.date_from:
                raise ValidationError(_('%s ends before it starts.', booking.display_name))
            if booking.booking_type != 'flight' and not booking.date_to:
                raise ValidationError(_('Enter the end date of %s.', booking.display_name))
        self.trip_id._check_booking_dates()

    # ------------------------------------------------------------------
    # Bookings can only change while their trip can
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        bookings = super().create(vals_list)
        if not self.env.su:
            # Bookings saved together with a new trip are part of creating it.
            existing = bookings.trip_id.filtered(lambda trip: trip.create_date != self.env.cr.now())
            existing.check_access('write')
            existing._check_editable()
        return bookings

    def write(self, vals):
        if not self.env.su:
            self.trip_id._check_editable()
            if vals.get('trip_id') and any(booking.trip_id.id != vals['trip_id'] for booking in self):
                raise UserError(_('A booking cannot move to another trip.'))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_only_editable(self):
        if not self.env.su:
            self.trip_id._check_editable()
