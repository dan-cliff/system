from datetime import timedelta

import pytz

from odoo import api, fields, models
from odoo.addons.base.models.res_partner import _tz_get
from odoo.exceptions import UserError, ValidationError

EVENT_STATES = [
    ('draft', 'Draft'),
    ('confirmed', 'Confirmed'),
    ('done', 'Finished'),
    ('cancelled', 'Cancelled'),
]

# What the Event picker of other apps may filter on (see web_name_search).
PICK_FIELDS = ('id', 'name', 'display_name', 'state', 'company_id', 'date_start', 'date_end')


class EmEvent(models.Model):
    _name = 'em.event'
    _description = 'Event'
    _inherit = ['website.published.multi.mixin', 'mail.thread', 'mail.activity.mixin', 'image.mixin']
    _order = 'date_start desc, id desc'

    name = fields.Char('Event', required=True, tracking=True, translate=True)
    active = fields.Boolean(default=True)
    state = fields.Selection(EVENT_STATES, string='Status', default='draft', required=True, readonly=True,
                             tracking=True, copy=False, index=True)
    type_id = fields.Many2one('em.event.type', string='Event Type', required=True, tracking=True,
                              index=True, ondelete='restrict')
    color = fields.Integer(related='type_id.color')
    user_id = fields.Many2one('res.users', string='Responsible', tracking=True, index=True,
                              default=lambda self: self.env.user, domain="[('share', '=', False)]")
    company_id = fields.Many2one('res.company', string='Company', required=True, index=True, tracking=True,
                                 default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id')
    date_start = fields.Datetime('Starts', required=True, tracking=True, index=True)
    date_end = fields.Datetime('Ends', required=True, tracking=True, index=True)
    tz = fields.Selection(_tz_get, string='Timezone', required=True, default=lambda self: self.env.user.tz or 'UTC',
                          help='The event page, tickets and emails show times in this timezone.')
    venue_id = fields.Many2one('em.venue', string='Venue', tracking=True, ondelete='restrict')
    summary = fields.Char('Short Description', translate=True, help='Shown in the list of events on the website.')
    description = fields.Html('Event Page', translate=True, sanitize_overridable=True)
    note = fields.Html('Internal Notes')

    # Sections: decided by the event type
    show_attendees = fields.Boolean(related='type_id.show_attendees')
    show_vendors = fields.Boolean(related='type_id.show_vendors')
    show_accommodation = fields.Boolean(related='type_id.show_accommodation')

    # Attendees
    ticket_ids = fields.One2many('em.event.ticket', 'event_id', string='Tickets', copy=True)
    max_attendees = fields.Integer('Maximum Attendees', help='Over all ticket types. 0 is no limit.')
    registration_start = fields.Datetime('Registration Opens', help='Empty: as soon as the event is published.')
    registration_end = fields.Datetime('Registration Closes', help='Empty: when the event ends.')
    attendees_open = fields.Boolean('Attendee Registration Open', compute='_compute_open')

    # Vendors
    stall_ids = fields.One2many('em.event.stall', 'event_id', string='Stalls', copy=True)
    vendor_online_purchase = fields.Boolean(
        'Vendors Can Purchase Online', compute='_compute_vendor_online_purchase', store=True, readonly=False,
        precompute=True, tracking=True,
        help='On: vendors pay for their stall in the online shop and are confirmed straight away. Off: their '
             'booking waits for our confirmation, and we invoice them separately.')
    vendor_registration_end = fields.Datetime('Vendor Registration Closes', help='Empty: when the event starts.')
    vendor_info = fields.Html('Information for Vendors', translate=True,
                              help='Shown on the stall booking page, e.g. set-up times and what to bring.')
    vendors_open = fields.Boolean('Vendor Registration Open', compute='_compute_open')

    # Accommodation
    accommodation_ids = fields.One2many('em.event.accommodation', 'event_id', string='Accommodation Options',
                                        copy=True)

    # Registrations
    registration_ids = fields.One2many('em.registration', 'event_id', string='Registrations')
    attendee_registration_count = fields.Integer('Attendee Registrations', compute='_compute_registration_stats')
    vendor_registration_count = fields.Integer('Vendor Registrations', compute='_compute_registration_stats')
    vendor_waiting_count = fields.Integer('Vendors to Confirm', compute='_compute_registration_stats')
    attendee_count = fields.Integer('Attendees', compute='_compute_registration_stats')
    checked_in_count = fields.Integer('Checked In', compute='_compute_registration_stats')
    amount_registrations = fields.Monetary('Registration Income', compute='_compute_registration_stats',
                                           help='The total of the confirmed registrations, tax included.')

    # Who people contact with questions; the Helpdesk integration fills these in.
    help_email = fields.Char('Help Email', help='Given in the emails about this event and on its page.')
    help_url = fields.Char('Help Page', help='Given in the emails about this event and on its page.')

    # Repeating events
    series_id = fields.Many2one('em.event.series', string='Repeats', readonly=True, copy=False, index='btree_not_null',
                                ondelete='set null')
    series_summary = fields.Char(related='series_id.summary', string='Repeat Rule')

    _dates_ordered = models.Constraint('CHECK (date_end >= date_start)', 'The event ends before it starts.')
    _max_attendees_positive = models.Constraint(
        'CHECK (max_attendees >= 0)', 'The maximum number of attendees cannot be negative.')

    # ------------------------------------------------------------------
    # Computes and checks
    # ------------------------------------------------------------------
    @api.depends('type_id')
    def _compute_vendor_online_purchase(self):
        for event in self:
            event.vendor_online_purchase = event.type_id.vendor_online_purchase

    @api.depends('name', 'date_start', 'tz')
    def _compute_display_name(self):
        # Repeating events share their name: the date tells them apart.
        for event in self:
            start = event._em_local(event.date_start)
            event.display_name = f'{event.name} ({start:%d/%m/%Y})' if start and event.name else event.name

    def _compute_website_url(self):
        for event in self:
            event.website_url = f"/events/{self.env['ir.http']._slug(event)}" if event.id else '#'

    @api.depends('state', 'is_published', 'date_start', 'date_end', 'registration_start', 'registration_end',
                 'vendor_registration_end', 'show_attendees', 'show_vendors')
    def _compute_open(self):
        now = fields.Datetime.now()
        for event in self:
            live = (event.state == 'confirmed' and event.is_published and event.date_end and event.date_end > now
                    and (not event.registration_start or event.registration_start <= now))
            event.attendees_open = bool(
                live and event.show_attendees and (event.registration_end or event.date_end) > now)
            event.vendors_open = bool(
                live and event.show_vendors and (event.vendor_registration_end or event.date_start) > now)

    def _compute_registration_stats(self):
        Registration = self.env['em.registration']
        Attendee = self.env['em.attendee']
        stats = {}
        for event, kind, state, count, total in Registration._read_group(
                [('event_id', 'in', self.ids), ('state', 'in', ('submitted', 'confirmed'))],
                ['event_id', 'kind', 'state'], ['__count', 'amount_total:sum']):
            stats[event.id, kind, state] = (count, total)
        attendees = {}
        for event, checked_in, count in Attendee._read_group(
                [('event_id', 'in', self.ids), ('registration_id.state', '=', 'confirmed')],
                ['event_id', 'is_checked_in'], ['__count']):
            attendees[event.id, checked_in] = count
        for event in self:
            def get(kind, state, event=event):
                return stats.get((event.id, kind, state), (0, 0.0))
            event.attendee_registration_count = get('attendee', 'confirmed')[0] + get('attendee', 'submitted')[0]
            event.vendor_waiting_count = get('vendor', 'submitted')[0]
            event.vendor_registration_count = get('vendor', 'confirmed')[0] + event.vendor_waiting_count
            event.amount_registrations = get('attendee', 'confirmed')[1] + get('vendor', 'confirmed')[1]
            event.checked_in_count = attendees.get((event.id, True), 0)
            event.attendee_count = event.checked_in_count + attendees.get((event.id, False), 0)

    @api.constrains('website_id', 'company_id')
    def _check_website_company(self):
        for event in self:
            if event.website_id and event.website_id.company_id != event.company_id:
                raise ValidationError(self.env._(
                    'The website %(website)s belongs to %(company)s: what it sells goes to that company. Pick a '
                    'website of %(event_company)s.', website=event.website_id.name,
                    company=event.website_id.company_id.name, event_company=event.company_id.name))

    @api.constrains('company_id')
    def _check_company_change(self):
        for event in self:
            if event.sudo().registration_ids.filtered(lambda r: r.company_id != event.company_id):
                raise ValidationError(self.env._(
                    'The company of %s cannot change any more: it already has registrations.', event.name))

    @api.onchange('date_start')
    def _onchange_date_start(self):
        if self.date_start and (not self.date_end or self.date_end < self.date_start):
            self.date_end = self.date_start + timedelta(hours=8)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_registrations(self):
        booked = self.filtered(lambda e: e.sudo().registration_ids.filtered(
            lambda r: r.state not in ('draft', 'cancelled')))
        if booked:
            raise UserError(self.env._(
                '%s has registrations. Cancel the event instead of deleting it.', ', '.join(booked.mapped('name'))))

    def unlink(self):
        self.env['em.event.series'].sudo()._em_before_event_unlink(self)
        return super().unlink()

    def copy_data(self, default=None):
        vals_list = super().copy_data(default)
        if 'name' not in (default or {}):
            for event, vals in zip(self, vals_list):
                vals['name'] = self.env._('%s (copy)', event.name)
        return vals_list

    # ------------------------------------------------------------------
    # Times, in the event's own timezone
    # ------------------------------------------------------------------
    def _em_tz(self):
        self.ensure_one()
        return pytz.timezone(self.tz or 'UTC')

    def _em_local(self, value):
        """A stored (UTC) datetime as local time at the event."""
        if not value:
            return False
        return pytz.utc.localize(value).astimezone(self._em_tz()).replace(tzinfo=None)

    def _em_utc(self, value):
        """A local time at the event as the UTC datetime to store."""
        return self._em_tz().localize(value).astimezone(pytz.utc).replace(tzinfo=None)

    def _em_shift(self, value, days):
        """The same local time a number of days later (daylight saving aware)."""
        return self._em_utc(self._em_local(value) + timedelta(days=days)) if value else False

    def _em_dates_label(self):
        """E.g. "14/03/2027 09:00 – 15:00"."""
        self.ensure_one()
        start, end = self._em_local(self.date_start), self._em_local(self.date_end)
        if start.date() == end.date():
            return f'{start:%d/%m/%Y %H:%M} – {end:%H:%M}'
        return f'{start:%d/%m/%Y %H:%M} – {end:%d/%m/%Y %H:%M}'

    def _em_days(self):
        """The days the event runs on, in its own timezone."""
        self.ensure_one()
        start, end = self._em_local(self.date_start).date(), self._em_local(self.date_end).date()
        return [start + timedelta(days=n) for n in range((end - start).days + 1)]

    # ------------------------------------------------------------------
    # Status
    # ------------------------------------------------------------------
    def action_confirm(self):
        self.write({'state': 'confirmed'})

    def action_done(self):
        self.write({'state': 'done'})

    def action_cancel(self):
        self.write({'state': 'cancelled'})

    def action_draft(self):
        self.write({'state': 'draft'})

    def action_publish(self):
        for event in self:
            if event.state == 'draft':
                raise UserError(self.env._('Confirm "%s" before you publish it.', event.name))
            event._em_get_website()
        self.write({'is_published': True})

    def action_unpublish(self):
        self.write({'is_published': False})

    @api.model
    def _cron_finish_events(self):
        self.search([('state', '=', 'confirmed'), ('date_end', '<', fields.Datetime.now())]).write({'state': 'done'})

    # ------------------------------------------------------------------
    # Buttons
    # ------------------------------------------------------------------
    def _em_registration_action(self, kind, name):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(f'event_management.action_em_registration_{kind}')
        action.update(name=name, domain=[('event_id', '=', self.id), ('kind', '=', kind)],
                      context={'default_event_id': self.id, 'default_kind': kind})
        return action

    def action_view_attendee_registrations(self):
        return self._em_registration_action('attendee', self.env._('Attendee Registrations'))

    def action_view_vendor_registrations(self):
        return self._em_registration_action('vendor', self.env._('Vendor Registrations'))

    def action_view_attendees(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('event_management.action_em_attendee')
        action['domain'] = [('event_id', '=', self.id), ('registration_id.state', '=', 'confirmed')]
        return action

    def action_repeat(self):
        """Set up the repetition, or open it when there is one."""
        self.ensure_one()
        action = {
            'type': 'ir.actions.act_window',
            'name': self.env._('Repeat Event'),
            'res_model': 'em.event.series',
            'view_mode': 'form',
            'target': 'new',
        }
        if self.series_id:
            action['res_id'] = self.series_id.id
        else:
            start = self._em_local(self.date_start).date()
            action['context'] = {
                'default_template_event_id': self.id,
                'default_date_start': fields.Date.to_string(start),
                f'default_{self.env["em.event.series"]._em_weekday_field(start)}': True,
            }
        return action

    def action_view_series(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('event_management.action_em_event')
        action.update(name=self.env._('Repeating Event'), domain=[('series_id', '=', self.series_id.id)], context={})
        return action

    def action_apply_to_following(self):
        self.ensure_one()
        return self.series_id._em_apply_to_following(self)

    def _em_series_values(self):
        """What "copy to the following events" copies, besides the dates and what
        can be booked. The integration modules add their own fields."""
        self.ensure_one()
        return {
            **{name: self[name].id for name in ('type_id', 'user_id', 'venue_id', 'website_id')},
            **{name: self[name] for name in (
                'tz', 'summary', 'description', 'max_attendees', 'vendor_online_purchase', 'vendor_info',
                'help_email', 'help_url', 'image_1920')},
        }

    def action_email_registrations(self):
        """Write one email that goes to every confirmed registration."""
        self.ensure_one()
        registrations = self.env['em.registration'].search(
            [('event_id', '=', self.id), ('state', '=', 'confirmed'), ('email', '!=', False)])
        if not registrations:
            raise UserError(self.env._('There are no confirmed registrations with an email address yet.'))
        return registrations._em_email_action()

    # ------------------------------------------------------------------
    # Website
    # ------------------------------------------------------------------
    @api.model
    def _em_website_domain(self, website, preview=False):
        """The events a website shows. Only those of its own company: what the
        website sells is paid to that company. ``preview`` leaves out whether they
        are published and confirmed."""
        domain = [('company_id', '=', website.company_id.id), ('website_id', 'in', (False, website.id))]
        if not preview:
            domain += [('is_published', '=', True), ('state', 'in', ('confirmed', 'done'))]
        return domain

    def _em_get_website(self):
        """The website that shows this event: its own, else one of its company."""
        self.ensure_one()
        Website = self.env['website'].sudo()
        current = Website.get_current_website()
        website = self.website_id.sudo()
        if not website and current.company_id == self.company_id:
            website = current
        website = website or Website.search([('company_id', '=', self.company_id.id)], limit=1)
        if not website:
            raise UserError(self.env._(
                '"%(event)s" belongs to %(company)s, which has no website, so it has no event page. A website only '
                'shows events of its own company, because that company is paid for what it sells. Change the '
                "event's Company, or make a website for %(company)s.",
                event=self.name, company=self.company_id.name))
        return website

    def open_website_url(self):
        """Open the event page on a website that shows it, not simply the current one."""
        self.ensure_one()
        website = self._em_get_website()
        Website = self.env['website']
        if website.domain and website != Website.get_current_website():
            return {
                'type': 'ir.actions.act_url',
                'url': f'{website.domain}{Website.get_client_action_url(self.website_url)}&website_id={website.id}',
                'target': 'self',
            }
        return Website.get_client_action(self.website_url, False, website.id)

    def _em_places_left(self):
        """Places left under the event's own maximum, or None without one."""
        self.ensure_one()
        if not self.max_attendees:
            return None
        booked = self.env['em.registration.line'].sudo()._read_group(
            [('event_id', '=', self.id), ('ticket_id', '!=', False), ('registration_id.holds_places', '=', True)],
            [], ['quantity:sum'])[0][0] or 0
        return max(self.max_attendees - booked, 0)

    def _em_options(self, kind):
        """What can be booked with a registration, as (main options, accommodation)."""
        self.ensure_one()
        event = self.sudo()
        main = event.ticket_ids if kind == 'attendee' else event.stall_ids
        stays = event.accommodation_ids.filtered(
            'for_attendees' if kind == 'attendee' else 'for_vendors') if event.show_accommodation else \
            event.accommodation_ids.browse()
        return main.filtered(lambda o: o._em_on_sale()), stays.filtered(lambda o: o._em_on_sale())

    def _em_check_places(self, wanted):
        """Raise when ``wanted`` ({option: quantity}) can't be booked. Locks the
        event so two people can't take the last place at the same time."""
        self.ensure_one()
        self.env.cr.execute('SELECT id FROM em_event WHERE id = %s FOR UPDATE', [self.id])
        tickets = 0
        for option, quantity in wanted.items():
            option.invalidate_recordset(['booked', 'remaining', 'is_sold_out'])
            if option.quantity and quantity > option.remaining:
                if not option.remaining:
                    raise UserError(self.env._('Sorry, "%s" is sold out.', option.name))
                raise UserError(self.env._('Sorry, only %(count)s of "%(option)s" left.',
                                           count=option.remaining, option=option.name))
            if option._name == 'em.event.ticket':
                tickets += quantity
        left = self._em_places_left() if tickets else None
        if left is not None and tickets > left:
            raise UserError(self.env._('Sorry, this event only has %s places left.', left)
                            if left else self.env._('Sorry, this event is full.'))

    # ------------------------------------------------------------------
    # Helpers for the integration modules (event_management_<app>)
    # ------------------------------------------------------------------
    def _em_link_count(self, model, field_name, domain=None, link='em_event_id'):
        """Count another app's records per event, for a smart button."""
        counts = {}
        if self.env[model].has_access('read'):
            counts = {event.id: count for event, count in self.env[model]._read_group(
                [(link, 'in', self.ids)] + (domain or []), [link], ['__count'])}
        for event in self:
            event[field_name] = counts.get(event.id, 0)

    def _em_link_action(self, model, name, xml_id=None, context=None):
        self.ensure_one()
        if xml_id:
            action = self.env['ir.actions.act_window']._for_xml_id(xml_id)
            action.pop('id', None)
        else:
            action = {'type': 'ir.actions.act_window', 'res_model': model, 'view_mode': 'list,form'}
        action.update(name=name, res_model=model, domain=[('em_event_id', '=', self.id)],
                      context=dict(context or {}, default_em_event_id=self.id, default_company_id=self.company_id.id))
        return action

    def _em_new_action(self, model, name, context=None, view_id=False):
        """Open a new record of another app for this event."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': name, 'res_model': model, 'view_mode': 'form',
            'views': [(view_id, 'form')], 'target': 'current',
            'context': dict(context or {}, default_em_event_id=self.id, default_company_id=self.company_id.id),
        }

    @api.model
    @api.readonly
    def web_name_search(self, name, specification, domain=None, operator='ilike', limit=100):
        # The Event field on other apps' records and on registrations: names
        # only, for our own users without access to the events themselves. The
        # domain runs as sudo, so only on fields that give nothing away.
        domain = list(domain or [])
        if (self.env.context.get('em_event_pick') and not self.env.su and self.env.user._is_internal()
                and all(isinstance(leaf, str) or leaf[0] in PICK_FIELDS for leaf in domain)):
            companies = [('company_id', 'in', self.env.companies.ids)]
            return super(EmEvent, self.sudo()).web_name_search(
                name, {'display_name': {}}, companies + domain, operator, limit)
        return super().web_name_search(name, specification, domain, operator, limit)
