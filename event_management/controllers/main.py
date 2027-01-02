from werkzeug.exceptions import NotFound

from odoo import _, fields, http
from odoo.exceptions import UserError, ValidationError
from odoo.http import request
from odoo.tools import email_normalize

PAGE_SIZE = 24
# Longest text a visitor may send per field.
MAX_LENGTH = {'customer_note': 2000, 'products_sold': 2000}


def _sitemap_events(env, rule, qs):
    website = env['website'].get_current_website()
    if not qs or qs.lower() in '/events':
        yield {'loc': '/events'}
    for event in env['em.event'].sudo().search(env['em.event']._em_website_domain(website)):
        if not qs or qs.lower() in event.website_url:
            yield {'loc': event.website_url}


class EventWebsite(http.Controller):

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _get_event(self, slug, preview=False):
        """The published event of a page, in sudo; 404 when this website doesn't
        show it. Events have no public access rights: everything the website
        shows of them goes through here.

        With ``preview``, staff who may read the event also get it before it is
        published or confirmed."""
        event_id = request.env['ir.http']._unslug(slug)[1]
        event = request.env['em.event'].sudo().browse(event_id or 0).exists()
        preview = (preview and request.env.user._is_internal()
                   and event.with_user(request.env.user).has_access('read'))
        if event and event.active and event.filtered_domain(
                request.env['em.event']._em_website_domain(request.website, preview=preview)):
            return event
        raise NotFound()

    def _parse_items(self, event, kind, post):
        """{option: quantity} from fields named like "main_12" or "stay_3"."""
        main, stays = event._em_options(kind)
        items = {}
        for prefix, options in (('main', main), ('stay', stays)):
            for option in options:
                try:
                    quantity = int(post.get(f'{prefix}_{option.id}') or 0)
                except ValueError:
                    quantity = 0
                if quantity > 0:
                    items[option] = min(quantity, option._em_max_per_order())
        return items

    def _parse_contact(self, post, names):
        values = {}
        for name in names:
            text = (post.get(name) or '').strip()
            values[name] = text[:MAX_LENGTH.get(name, 200)] or False
        return values

    def _check_contact(self, contact, required):
        """Error messages by field name."""
        errors = {name: _('Please fill this in.') for name in required if not contact.get(name)}
        if contact.get('email') and not email_normalize(contact['email']):
            errors['email'] = _('This email address is not valid.')
        return errors

    def _contact_defaults(self):
        if request.env.user._is_public():
            return {}
        partner = request.env.user.partner_id
        return {'contact_name': partner.name, 'email': partner.email, 'phone': partner.phone,
                'business_name': partner.commercial_company_name or '', 'business_number': partner.vat or ''}

    def _finish(self, registration):
        """Where to go after registering: to the cart when there is something to pay."""
        if registration.state == 'pending':
            order_sudo = request.cart or request.website._create_cart()
            order_sudo._em_add_registration(registration)
            return request.redirect('/shop/cart')
        registration._portal_ensure_token()
        return request.redirect(registration.get_portal_url(query_string='&registered=1'))

    def _register(self, event, kind, contact, items, people=None):
        if not request.env.user._is_public():
            contact['partner_id'] = request.env.user.partner_id.id
        return request.env['em.registration'].sudo()._em_register(event, kind, contact, items, people)

    # ------------------------------------------------------------------
    # Pages
    # ------------------------------------------------------------------
    @http.route(['/events', '/events/page/<int:page>'], type='http', auth='public', website=True,
                sitemap=_sitemap_events)
    def events(self, page=1, type=None, when=None, **kw):
        Event = request.env['em.event'].sudo()
        base = Event._em_website_domain(request.website)
        now = fields.Datetime.now()
        past = when == 'past'
        domain = base + ([('date_end', '<', now)] if past else [('date_end', '>=', now)])
        types = Event.search(domain).type_id.sorted('sequence')
        event_type = types.filtered(lambda t: str(t.id) == type)
        if event_type:
            domain.append(('type_id', '=', event_type.id))
        count = Event.search_count(domain)
        args = {key: value for key, value in (('type', type if event_type else None), ('when', when)) if value}
        pager = request.website.pager(url='/events', total=count, page=page, step=PAGE_SIZE, url_args=args)
        events = Event.search(domain, order='date_start desc' if past else 'date_start', limit=PAGE_SIZE,
                              offset=pager['offset'])
        return request.render('event_management.events_page', {
            'events': events, 'types': types, 'event_type': event_type, 'past': past, 'pager': pager,
        })

    @http.route('/events/<string:slug>', type='http', auth='public', website=True, sitemap=False)
    def event(self, slug, error=None, **kw):
        event = self._get_event(slug, preview=True)
        main, stays = event._em_options('attendee')
        return request.render('event_management.event_page', {
            'event': event, 'main_object': event, 'tickets': main if event.show_attendees else main.browse(),
            'stays': stays, 'left': event._em_places_left(), 'error': error and {
                'none': _('Choose at least one ticket first.'),
            }.get(error),
            'stalls': event._em_options('vendor')[0] if event.show_vendors else event.stall_ids.browse(),
        })

    @http.route('/events/<string:slug>/calendar.ics', type='http', auth='public', website=True, sitemap=False)
    def event_ics(self, slug, **kw):
        """Add to calendar."""
        event = self._get_event(slug)

        def clean(text):
            return (text or '').replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\n', '\\n')

        place = ', '.join(part for part in (event.venue_id.name, event.venue_id and event.venue_id._em_address()) if part)
        lines = [
            'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Events//EN', 'BEGIN:VEVENT',
            f'UID:em-event-{event.id}@{request.httprequest.host}',
            f'DTSTAMP:{fields.Datetime.now():%Y%m%dT%H%M%SZ}',
            f'DTSTART:{event.date_start:%Y%m%dT%H%M%SZ}', f'DTEND:{event.date_end:%Y%m%dT%H%M%SZ}',
            f'SUMMARY:{clean(event.name)}', f'LOCATION:{clean(place)}', f'URL:{event.website_absolute_url}',
            'END:VEVENT', 'END:VCALENDAR', '',
        ]
        return request.make_response('\r\n'.join(lines), headers=[
            ('Content-Type', 'text/calendar; charset=utf-8'),
            ('Content-Disposition', 'attachment; filename="event.ics"'),
        ])

    # ------------------------------------------------------------------
    # Attendees: pick tickets on the event page, then fill in who is coming
    # ------------------------------------------------------------------
    @http.route('/events/<string:slug>/register', type='http', auth='public', website=True, sitemap=False,
                methods=['GET', 'POST'])
    def register(self, slug, **post):
        event = self._get_event(slug)
        items = self._parse_items(event, 'attendee', post)
        tickets = {option: qty for option, qty in items.items() if option._name == 'em.event.ticket'}
        if not event.attendees_open or not tickets:
            return request.redirect(f'{event.website_url}?error=none#register')
        contact, errors, error = self._contact_defaults(), {}, None
        if request.httprequest.method == 'POST' and not post.get('website_url'):  # website_url: honeypot
            contact = self._parse_contact(post, ('contact_name', 'email', 'phone', 'customer_note'))
            errors = self._check_contact(contact, ('contact_name', 'email'))
            people = {ticket: [{
                'name': (post.get(f'name_{ticket.id}_{n}') or '').strip()[:200],
                'email': email_normalize(post.get(f'email_{ticket.id}_{n}') or '') or False,
            } for n in range(qty)] for ticket, qty in tickets.items()}
            if not errors:
                try:
                    with request.env.cr.savepoint():
                        registration = self._register(event, 'attendee', contact, items, people)
                    return self._finish(registration)
                except (UserError, ValidationError) as exc:
                    error = str(exc)
        return request.render('event_management.register_page', {
            'event': event, 'main_object': event, 'items': items, 'tickets': tickets, 'contact': contact,
            'errors': errors, 'error': error, 'post': post,
            'total': sum(option._em_price_with_tax() * qty for option, qty in items.items()),
        })

    # ------------------------------------------------------------------
    # Vendors
    # ------------------------------------------------------------------
    @http.route('/events/<string:slug>/vendor', type='http', auth='public', website=True, sitemap=False,
                methods=['GET', 'POST'])
    def vendor(self, slug, **post):
        event = self._get_event(slug)
        if not event.vendors_open:
            return request.redirect(event.website_url)
        stalls, stays = event._em_options('vendor')
        contact, errors, error = self._contact_defaults(), {}, None
        categories = request.env['em.vendor.category'].sudo().search([])
        if request.httprequest.method == 'POST' and not post.get('website_url'):
            contact = self._parse_contact(post, (
                'business_name', 'business_number', 'contact_name', 'email', 'phone', 'products_sold', 'customer_note'))
            errors = self._check_contact(contact, ('business_name', 'contact_name', 'email', 'phone', 'products_sold'))
            category = categories.filtered(lambda c: str(c.id) == post.get('vendor_category_id'))
            contact.update(vendor_category_id=category.id, needs_power=bool(post.get('needs_power')))
            if not errors:
                try:
                    with request.env.cr.savepoint():
                        registration = self._register(event, 'vendor', contact, self._parse_items(event, 'vendor', post))
                    return self._finish(registration)
                except (UserError, ValidationError) as exc:
                    error = str(exc)
        return request.render('event_management.vendor_page', {
            'event': event, 'main_object': event, 'stalls': stalls, 'stays': stays, 'categories': categories,
            'contact': contact, 'errors': errors, 'error': error, 'post': post,
        })
