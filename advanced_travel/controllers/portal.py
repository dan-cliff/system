from odoo import fields, http
from odoo.exceptions import AccessError, MissingError, UserError, ValidationError
from odoo.http import request

from odoo.addons.portal.controllers.portal import CustomerPortal


class TravelPortal(CustomerPortal):
    """Trips for people without a full login (subcontractors, volunteers): a
    portal user whose employee record links to their login. They read trips
    through the portal record rules; requesting and cancelling run as sudo after
    the checks here and in the workflow."""

    def _travel_employee(self):
        return request.env['hr.employee'].sudo().search([('user_id', '=', request.env.uid)], limit=1)

    def _travel_can_request(self, employee):
        return bool(employee) and employee.company_id.travel_portal_requests

    def _travel_domain(self):
        """The user's own trips. Searched as sudo: portal users can't search on
        employees, and the domain is what they may open."""
        uid = request.env.uid
        return ['|', '|', '|', ('requester_id', '=', uid), ('create_uid', '=', uid),
                ('traveller_ids.user_id', '=', uid), ('involved_user_ids', 'in', [uid])]

    def _travel_trip(self, trip_id):
        trip = request.env['travel.trip'].browse(trip_id).exists()
        try:
            trip.ensure_one()
            trip.check_access('read')
        except (AccessError, MissingError, ValueError):
            raise request.not_found() from None
        return trip

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        if not counters:
            # The home page itself, not the counters it loads afterwards.
            values['show_travel'] = bool(
                self._travel_employee() or request.env['travel.trip'].sudo().search_count(self._travel_domain(), limit=1))
        return values

    @http.route('/my/trips', type='http', auth='user', website=True)
    def travel_trips(self, **kw):
        return request.render('advanced_travel.portal_trips', {
            'trips': request.env['travel.trip'].sudo().search(self._travel_domain()), 'can_request': self._travel_can_request(self._travel_employee()),
            'page_name': 'travel'})

    @http.route('/my/trips/<int:trip_id>', type='http', auth='user', website=True)
    def travel_trip(self, trip_id, **kw):
        return self._travel_render_trip(self._travel_trip(trip_id))

    def _travel_render_trip(self, trip, error=None):
        return request.render('advanced_travel.portal_trip', {
            'trip': trip.sudo(), 'error': error, 'page_name': 'travel',
            'can_cancel': trip._is_requester() and trip.state != 'cancelled'})

    @http.route('/my/trips/<int:trip_id>/cancel', type='http', auth='user', website=True, methods=['POST'])
    def travel_trip_cancel(self, trip_id, **post):
        trip = self._travel_trip(trip_id)
        try:
            trip.action_cancel()
        except (AccessError, UserError) as e:
            return self._travel_render_trip(trip, str(e))
        return request.redirect('/my/trips/%d' % trip.id)

    @http.route('/my/trips/new', type='http', auth='user', website=True, methods=['GET', 'POST'])
    def travel_trip_new(self, **post):
        employee = self._travel_employee()
        if not self._travel_can_request(employee):
            raise request.not_found()
        error = None
        if request.httprequest.method == 'POST':
            try:
                with request.env.cr.savepoint():
                    trip = request.env['travel.trip'].sudo().create(self._travel_values(employee, post))
                    trip.action_submit()
                return request.redirect('/my/trips/%d' % trip.id)
            except (UserError, ValidationError) as e:
                error = str(e)
        env = request.env
        return request.render('advanced_travel.portal_trip_new', {
            'error': error, 'post': post, 'page_name': 'travel',
            'purposes': env['travel.purpose'].sudo().search([]),
            'cabins': env['travel.cabin.class'].sudo().search([]),
            'countries': env['res.country'].sudo().search([]),
            'default_country': (employee.address_id.country_id or employee.company_id.country_id).id,
        })

    # ------------------------------------------------------------------
    # Reading the form
    # ------------------------------------------------------------------
    def _travel_values(self, employee, post):
        env = request.env

        def text(name):
            return (post.get(name) or '').strip()

        def date(name, label, required=True):
            try:
                value = fields.Date.to_date(text(name)) if text(name) else False
            except ValueError:
                value = False
            if required and not value:
                raise UserError(env._('Enter the date: %s.', label))
            return value

        def option(name, model):
            record = env[model].sudo().browse(int(text(name)) if text(name).isdigit() else 0).exists()
            if not record:
                raise UserError(env._('Choose an option in every list.'))
            return record.id

        def cost(name):
            try:
                return float(text(name) or 0)
            except ValueError:
                raise UserError(env._('Enter the estimated costs as numbers.')) from None

        if not text('name') or not text('destination'):
            raise UserError(env._('Enter what the trip is for and its destination.'))
        country = option('country_id', 'res.country')
        labels = {
            'flight': (env._('flight departure'), env._('flight return')),
            'hotel': (env._('hotel check-in'), env._('hotel check-out')),
            'car': (env._('car pick-up'), env._('car drop-off')),
        }
        bookings = []
        for kind, (start, end) in labels.items():
            if not post.get(kind):
                continue
            booking = {
                'booking_type': kind, 'destination': text('destination'), 'country_id': country,
                'date_from': date(kind + '_from', start),
                'date_to': date(kind + '_to', end, required=kind != 'flight'),
                'estimated_cost': cost(kind + '_cost'), 'note': text(kind + '_note'),
            }
            if kind == 'flight':
                if not text('flight_origin'):
                    raise UserError(env._('Enter where the flight leaves from.'))
                booking.update(origin=text('flight_origin'),
                               cabin_class_id=option('flight_cabin', 'travel.cabin.class'))
            bookings.append((0, 0, booking))
        return {
            'name': text('name'), 'purpose_id': option('purpose_id', 'travel.purpose'), 'note': text('note'),
            'requester_id': env.uid, 'traveller_ids': [(6, 0, employee.ids)], 'company_id': employee.company_id.id,
            'destination': text('destination'), 'country_id': country,
            'date_from': date('date_from', env._('first travel day')),
            'date_to': date('date_to', env._('last travel day')), 'booking_ids': bookings,
        }
