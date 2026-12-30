from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import float_compare

# Fixed list: each type has its own fields and Sabre calls (CLAUDE.md > Choice fields).
BOOKING_TYPES = [('flight', 'Flight'), ('hotel', 'Hotel'), ('car', 'Car')]

GROUP_BOOK = 'advanced_travel.group_trip_book'
# Where a booking is with the booking desk; code depends on it.
BOOKING_STATES = [
    ('to_book', 'To Book'),
    ('change', 'Needs Changing'),
    ('booked', 'Booked'),
    ('to_cancel', 'To Cancel'),
    ('cancelled', 'Cancelled'),
]
# The supplier still holds something for these.
HELD_STATES = ('booked', 'change', 'to_cancel')
# Trips the booking desk works on.
DESK_TRIP_STATES = ('approved', 'booked', 'completed')
# Filled in by the booking desk.
DESK_FIELDS = {
    'supplier', 'reference', 'flight_number', 'time_from', 'time_to', 'actual_cost', 'ticket_ids',
}
# Where the travellers are: by the requester, then by the booking desk.
STAY_FIELDS = {'destination_type', 'work_location_id', 'stay_from', 'stay_to'}
STATUS_FIELDS = {'state', 'booked_by_id', 'booked_date'}
# Changing these on something already booked means changing it with the supplier.
MATERIAL_FIELDS = (
    'booking_type', 'origin', 'origin_country_id', 'destination', 'country_id', 'date_from', 'date_to',
    'cabin_class_id',
)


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

    # Booking desk
    state = fields.Selection(BOOKING_STATES, string='Booking Status', default='to_book', required=True,
                             readonly=True, copy=False, index=True)
    supplier = fields.Char(string='Supplier', copy=False, help='The airline, hotel or car hire company.')
    reference = fields.Char(string='Booking Reference', copy=False)
    flight_number = fields.Char(string='Flight Numbers', copy=False, help='E.g. QF401, return QF430.')
    time_from = fields.Float(string='Start Time', copy=False, help='Local time of the departure, check-in or pick-up.')
    time_to = fields.Float(string='End Time', copy=False,
                           help='Local time of the return flight, check-out or drop-off.')
    actual_cost = fields.Monetary(string='Actual Cost', copy=False, help='For all travellers together.')
    ticket_ids = fields.Many2many(
        'ir.attachment', 'travel_booking_ticket_rel', 'booking_id', 'attachment_id', string='Tickets', copy=False,
        help='Tickets and vouchers. Everyone who can open the trip can open them at any time.')
    booked_by_id = fields.Many2one('res.users', string='Booked By', readonly=True, copy=False)
    booked_date = fields.Datetime(string='Booked On', readonly=True, copy=False)
    can_book = fields.Boolean(compute='_compute_can_book')
    traveller_ids = fields.Many2many(related='trip_id.traveller_ids', string='Travellers')
    trip_state = fields.Selection(related='trip_id.state', string='Trip Status')
    traveller_details = fields.Html(
        string='Traveller Details', compute='_compute_traveller_details', sanitize=False, groups=GROUP_BOOK)

    # Where the travellers are (see travel.presence)
    destination_type = fields.Selection(
        [('company', 'Company Location'), ('other', 'Somewhere Else')], string='Travelling To', required=True,
        default='other')
    work_location_id = fields.Many2one(
        'hr.work.location', string='Company Location', compute='_compute_work_location_id', store=True,
        readonly=False, ondelete='restrict', help='One of the Work Locations in Personnel.')
    stay_from = fields.Date(string='At Destination From', compute='_compute_stay', store=True, readonly=False)
    stay_to = fields.Date(string='At Destination To', compute='_compute_stay', store=True, readonly=False)

    @api.depends('booking_type')
    def _compute_cabin_class_id(self):
        standard = self.env['travel.cabin.class'].search([('is_upgrade', '=', False)], limit=1)
        for booking in self:
            if booking.booking_type != 'flight':
                booking.cabin_class_id = False
            elif not booking.cabin_class_id:
                booking.cabin_class_id = standard

    @api.depends('destination_type')
    def _compute_work_location_id(self):
        for booking in self:
            if booking.destination_type != 'company':
                booking.work_location_id = False

    @api.depends('date_from', 'date_to', 'trip_id.date_to')
    def _compute_stay(self):
        for booking in self:
            booking.stay_from = booking.date_from
            # A one-way flight: until the end of the trip.
            booking.stay_to = booking.date_to or booking.trip_id.date_to or booking.date_from

    @api.depends_context('uid')
    @api.depends('state', 'trip_id.state')
    def _compute_can_book(self):
        for booking in self:
            booking.can_book = booking._user_can_book()

    @api.depends('trip_id.traveller_ids', 'date_to', 'trip_id.date_to')
    def _compute_traveller_details(self):
        """What suppliers ask for, straight from Personnel, for the booking desk
        only (approvers don't see it)."""
        missing, expires = _('Missing'), _('expires before the trip ends')
        for booking in self:
            if not booking.sudo(False)._user_can_book():
                booking.traveller_details = False
                continue
            rows = Markup('')
            for employee in booking.trip_id._travellers():
                expiry = employee.passport_expiration_date
                expired = expiry and expiry < (booking.trip_id.date_to or fields.Date.today())
                values = [
                    employee.legal_name or employee.name,
                    employee.birthday and employee.birthday.strftime('%d/%m/%Y'),
                    employee.country_id.name,
                    employee.passport_id,
                    expiry and expiry.strftime('%d/%m/%Y') + (' (%s)' % expires if expired else ''),
                ]
                rows += Markup('<tr>%s</tr>') % Markup('').join(
                    Markup('<td>%s</td>') % (value or missing) for value in values)
            booking.traveller_details = Markup(
                '<table class="table table-sm"><thead><tr><th>%s</th><th>%s</th><th>%s</th><th>%s</th><th>%s</th></tr>'
                '</thead><tbody>%s</tbody></table>') % (
                    _('Legal Name'), _('Date of Birth'), _('Nationality'), _('Passport'), _('Passport Expiry'), rows)

    @api.depends('booking_type', 'destination')
    def _compute_display_name(self):
        types = dict(self._fields['booking_type']._description_selection(self.env))
        for booking in self:
            booking.display_name = _('%(type)s: %(place)s', type=types.get(booking.booking_type, ''),
                                     place=booking.destination or '')

    @api.constrains('estimated_cost', 'actual_cost')
    def _check_cost(self):
        if any(booking.estimated_cost < 0 or booking.actual_cost < 0 for booking in self):
            raise ValidationError(_('A cost cannot be negative.'))

    @api.constrains('destination_type', 'work_location_id')
    def _check_work_location(self):
        if any(b.destination_type == 'company' and not b.work_location_id for b in self):
            raise ValidationError(_('Choose which company location the booking is to.'))

    @api.constrains('stay_from', 'stay_to')
    def _check_stay(self):
        for booking in self:
            if booking.stay_from and booking.stay_to and booking.stay_to < booking.stay_from:
                raise ValidationError(_('"At Destination To" of %s is before "At Destination From".',
                                        booking.display_name))

    @api.constrains('time_from', 'time_to')
    def _check_times(self):
        if any(not 0 <= time < 24 for booking in self for time in (booking.time_from, booking.time_to)):
            raise ValidationError(_('Enter times between 00:00 and 23:59.'))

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
    # The requester changes what was asked for while the trip can change, the
    # booking desk what was booked once it is approved.
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            for vals in vals_list:
                for name in DESK_FIELDS | STATUS_FIELDS:
                    vals.pop(name, None)
        bookings = super().create(vals_list)
        if not self.env.su:
            # Bookings saved together with a new trip are part of creating it.
            existing = bookings.trip_id.filtered(lambda trip: trip.create_date != self.env.cr.now())
            existing.check_access('write')
            existing._check_editable()
        return bookings

    def write(self, vals):
        names = set(vals)
        if not self.env.su:
            if STATUS_FIELDS & names:
                raise AccessError(_('Use the buttons on the booking to change its status.'))
            if names & DESK_FIELDS:
                self._check_can_book()
                if 'actual_cost' in vals and any(
                        b.state == 'booked' and b.currency_id.compare_amounts(b.actual_cost, vals['actual_cost'] or 0)
                        for b in self):
                    raise UserError(_('Use "Change Booking" before changing the cost of something booked.'))
            request = names - DESK_FIELDS - STAY_FIELDS
            requested = self if request else self.browse()
            if names & STAY_FIELDS:
                requested |= self.filtered(lambda booking: not booking._user_can_book())
            if requested:
                requested.trip_id.check_access('write')
                requested.trip_id._check_editable()
            if vals.get('trip_id') and any(booking.trip_id.id != vals['trip_id'] for booking in self):
                raise UserError(_('A booking cannot move to another trip.'))
        booked = self.filtered(lambda booking: booking.state == 'booked') if names & set(MATERIAL_FIELDS) else self.browse()
        before = {booking: booking._material() for booking in booked}
        result = super().write(vals)
        changed = booked.filtered(lambda booking: booking._material() != before[booking])
        if changed:
            changed.sudo().state = 'change'
        if 'ticket_ids' in vals:
            self._attach_tickets()
        if names & (STAY_FIELDS | {'state', 'date_from', 'date_to'}):
            self._sync_presence()
        return result

    def _material(self):
        self.ensure_one()
        return [self[name] for name in MATERIAL_FIELDS]

    @api.ondelete(at_uninstall=False)
    def _unlink_only_editable(self):
        if not self.env.su:
            self.trip_id._check_editable()
        if any(booking.state in HELD_STATES for booking in self):
            raise UserError(_('This is already booked: ask the booking desk to cancel it with the supplier first.'))

    def _attach_tickets(self):
        """Give the uploaded tickets to their booking, so whoever can open the
        booking can open them. Only files the user just uploaded: taking over
        another record's file would open it to people who can't see it."""
        for booking in self:
            for file in booking.sudo().ticket_ids:
                if file.res_model == self._name and file.res_id == booking.id:
                    continue
                if file.res_id or file.res_field or file.create_uid != self.env.user:
                    raise AccessError(_('Upload the ticket "%s" to the booking itself.', file.name))
                file.write({'res_model': self._name, 'res_id': booking.id, 'public': False})

    # ------------------------------------------------------------------
    # Booking desk
    # ------------------------------------------------------------------
    def _is_active(self):
        """Whether the booking counts in its trip (cancelled ones don't)."""
        self.ensure_one()
        return self.state not in ('to_cancel', 'cancelled')

    def _user_can_book(self):
        self.ensure_one()
        return self.env.user.has_group(GROUP_BOOK) and (
            self.sudo().trip_id.state in DESK_TRIP_STATES or self.sudo().state in HELD_STATES)

    def _check_can_book(self):
        self.check_access('read')
        for booking in self:
            if not booking._user_can_book():
                raise AccessError(_('Only the booking desk can do this, once the trip is approved.'))

    def action_book(self):
        """Record that it is booked, unless its price needs approving first."""
        self._check_can_book()
        self.ensure_one()
        trip = self.trip_id.sudo()
        if self.state not in ('to_book', 'change'):
            raise UserError(_('%s cannot be booked: its status is not To Book or Needs Changing.', self.display_name))
        if trip.state not in ('approved', 'booked'):
            raise UserError(_('%s has to be approved before it is booked.', trip.display_name))
        if not self.supplier or self.currency_id.is_zero(self.actual_cost):
            raise UserError(_('Enter the supplier and the actual cost first.'))
        booking = self.sudo()
        if booking._price_needs_approval():
            booking._resubmit_price()
            if trip.state != 'approved':
                return {
                    'type': 'ir.actions.client', 'tag': 'display_notification',
                    'params': {
                        'type': 'warning', 'sticky': True, 'title': _('Approval needed again'),
                        'message': _('The price is too far above what was approved, so the trip went back for '
                                     'approval. Do not book it yet: it returns here once approved.'),
                        'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
                    },
                }
        booking.write({'state': 'booked', 'booked_by_id': self.env.uid, 'booked_date': fields.Datetime.now()})
        trip.message_post(body=_('Booked %(booking)s with %(supplier)s, reference %(reference)s.',
                                 booking=booking.display_name, supplier=booking.supplier,
                                 reference=booking.reference or _('none')))
        trip._update_booked()
        return True

    def _price_needs_approval(self):
        """Whether booking this takes the trip more than the allowed percentage
        above its approved cost."""
        self.ensure_one()
        trip = self.trip_id
        active = trip._active_bookings()
        approved = sum(active.mapped('estimated_cost'))
        total = sum(b.actual_cost if b == self or b.state == 'booked' else b.estimated_cost for b in active)
        limit = approved * (1 + trip.company_id.travel_price_rise_percent / 100)
        return float_compare(total, limit, precision_rounding=trip.currency_id.rounding) > 0

    def _resubmit_price(self):
        """Put the trip through the Approval Rules again at its real prices."""
        self.ensure_one()
        trip = self.trip_id
        before = trip.estimated_cost
        for booking in trip._active_bookings():
            if booking == self or booking.state == 'booked':
                booking.estimated_cost = booking.actual_cost
        trip.message_post(body=_(
            'The cost went from %(before)s to %(after)s, more than %(percent)s%% above what was approved, so the '
            'Approval Rules were checked again.', before=trip.currency_id.format(before),
            after=trip.currency_id.format(trip.estimated_cost), percent='%g' % trip.company_id.travel_price_rise_percent))
        trip._log_decisions()
        trip.price_recheck = True
        trip._submit()

    def action_change_booking(self):
        self._check_can_book()
        if any(booking.state != 'booked' for booking in self):
            raise UserError(_('Only something booked can be changed.'))
        self.sudo().state = 'change'
        self.sudo().trip_id._update_booked()
        return True

    def action_cancel_booking(self):
        self._check_can_book()
        if any(booking.state == 'cancelled' for booking in self):
            raise UserError(_('This is already cancelled.'))
        for booking in self.sudo():
            booking.state = 'cancelled'
            booking.trip_id.message_post(body=_('Cancelled %s.', booking.display_name))
            booking.trip_id._update_booked()
        return True

    def action_open_trip(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'travel.trip', 'res_id': self.trip_id.id,
                'view_mode': 'form', 'views': [(False, 'form')]}

    def _sync_presence(self):
        bookings = self.sudo()
        presences = self.env['travel.presence'].sudo().search([('booking_id', 'in', bookings.ids)])
        self.env['travel.presence']._sync(bookings.trip_id.traveller_ids | presences.employee_id)
