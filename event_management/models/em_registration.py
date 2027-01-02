import uuid
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Command
from odoo.tools import email_normalize

CONFIRM_GROUP = 'event_management.group_em_registration_confirm'
CHECK_IN_GROUP = 'event_management.group_em_attendee_check_in'
KINDS = [('attendee', 'Attendee'), ('vendor', 'Vendor')]
# The workflow, which code depends on (CLAUDE.md > Choice fields).
REGISTRATION_STATES = [
    ('draft', 'New'),
    ('pending', 'Awaiting Payment'),
    ('submitted', 'Awaiting Confirmation'),
    ('confirmed', 'Confirmed'),
    ('declined', 'Declined'),
    ('cancelled', 'Cancelled'),
]
HOLDING_STATES = ('pending', 'submitted', 'confirmed')
OPTION_FIELDS = ('ticket_id', 'stall_id', 'accommodation_id')
OPTION_FIELD_BY_MODEL = {
    'em.event.ticket': 'ticket_id',
    'em.event.stall': 'stall_id',
    'em.event.accommodation': 'accommodation_id',
}


class EmRegistration(models.Model):
    """One booking for an event: an attendee's tickets or a vendor's stall,
    with any accommodation."""
    _name = 'em.registration'
    _description = 'Event Registration'
    _inherit = ['portal.mixin', 'mail.thread', 'mail.activity.mixin']
    _order = 'id desc'
    _rec_names_search = ['name', 'contact_name', 'business_name', 'email']
    _primary_email = 'email'
    _org_parent_field = 'event_id'

    name = fields.Char('Reference', readonly=True, copy=False, default='/', index=True)
    kind = fields.Selection(KINDS, string='Registration Type', required=True, default='attendee', index=True)
    state = fields.Selection(REGISTRATION_STATES, string='Status', default='draft', required=True, readonly=True,
                             tracking=True, copy=False, index=True)
    holds_places = fields.Boolean(compute='_compute_holds_places', store=True, index=True,
                                  help='Its tickets, stalls and accommodation count as booked.')
    event_id = fields.Many2one('em.event', string='Event', required=True, index=True, tracking=True,
                               ondelete='cascade')
    event_date_start = fields.Datetime(related='event_id.date_start', string='Event Starts', store=True)
    company_id = fields.Many2one(related='event_id.company_id', store=True, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    user_id = fields.Many2one(related='event_id.user_id', string='Responsible', store=True, index=True)
    show_accommodation = fields.Boolean(related='event_id.show_accommodation')

    partner_id = fields.Many2one('res.partner', string='Customer', index=True, tracking=True)
    contact_name = fields.Char('Contact Name', compute='_compute_contact', store=True, readonly=False, precompute=True)
    email = fields.Char('Email', compute='_compute_contact', store=True, readonly=False, precompute=True, tracking=True)
    phone = fields.Char('Phone', compute='_compute_contact', store=True, readonly=False, precompute=True)
    customer_note = fields.Text('Message from the Customer')
    note = fields.Html('Internal Notes')

    # Vendors
    business_name = fields.Char('Business Name', tracking=True)
    business_number = fields.Char('ABN')
    vendor_category_id = fields.Many2one('em.vendor.category', string='Vendor Category', ondelete='restrict')
    products_sold = fields.Text('What They Sell')
    needs_power = fields.Boolean('Needs Power')
    stall_location = fields.Char('Stall Position', tracking=True, help='Where they set up, e.g. "Row B, 4". On their ticket.')

    line_ids = fields.One2many('em.registration.line', 'registration_id', string='Booked', copy=True)
    attendee_ids = fields.One2many('em.attendee', 'registration_id', string='Tickets')
    attendee_count = fields.Integer('Number of Tickets', compute='_compute_attendee_count')
    checked_in_count = fields.Integer('Checked In', compute='_compute_attendee_count')
    amount_untaxed = fields.Monetary('Untaxed Amount', compute='_compute_amounts', store=True)
    amount_tax = fields.Monetary('Tax', compute='_compute_amounts', store=True)
    amount_total = fields.Monetary('Total', compute='_compute_amounts', store=True, tracking=True)

    sale_order_ids = fields.Many2many('sale.order', string='Online Orders', compute='_compute_sale_order_ids',
                                      compute_sudo=True)
    hold_until = fields.Datetime('Held Until', readonly=True, copy=False,
                                 help='Unpaid online registrations are cancelled after this.')
    confirmed_date = fields.Datetime('Confirmed On', readonly=True, copy=False)
    declined_reason = fields.Text('Reason Declined', readonly=True, copy=False)
    reminder_sent = fields.Boolean(readonly=True, copy=False)

    # ------------------------------------------------------------------
    # Computes and checks
    # ------------------------------------------------------------------
    @api.depends('state')
    def _compute_holds_places(self):
        for registration in self:
            registration.holds_places = registration.state in HOLDING_STATES

    @api.depends('partner_id')
    def _compute_contact(self):
        for registration in self:
            partner = registration.partner_id
            registration.contact_name = registration.contact_name or partner.name
            registration.email = registration.email or partner.email
            registration.phone = registration.phone or partner.phone

    @api.depends('name', 'business_name', 'contact_name')
    def _compute_display_name(self):
        for registration in self:
            who = registration.business_name or registration.contact_name
            registration.display_name = ' – '.join(part for part in (registration.name, who) if part and part != '/') \
                or self.env._('New Registration')

    @api.depends('line_ids.price_subtotal', 'line_ids.price_total')
    def _compute_amounts(self):
        for registration in self:
            registration.amount_untaxed = sum(registration.line_ids.mapped('price_subtotal'))
            registration.amount_total = sum(registration.line_ids.mapped('price_total'))
            registration.amount_tax = registration.amount_total - registration.amount_untaxed

    @api.depends('attendee_ids.is_checked_in')
    def _compute_attendee_count(self):
        for registration in self:
            registration.attendee_count = len(registration.attendee_ids)
            registration.checked_in_count = len(registration.attendee_ids.filtered('is_checked_in'))

    @api.depends('line_ids.sale_line_ids.order_id')
    def _compute_sale_order_ids(self):
        for registration in self:
            registration.sale_order_ids = registration.line_ids.sale_line_ids.order_id

    def _compute_access_url(self):
        super()._compute_access_url()
        for registration in self:
            registration.access_url = f'/my/registrations/{registration.id}'

    @api.constrains('event_id', 'line_ids')
    def _check_lines_event(self):
        for registration in self:
            if any(line._em_option().event_id != registration.event_id for line in registration.sudo().line_ids):
                raise ValidationError(self.env._('Everything booked must belong to the event %s.',
                                                 registration.sudo().event_id.name))

    @api.onchange('event_id')
    def _onchange_event_id(self):
        if self.line_ids.filtered(lambda line: line.sudo()._em_option().event_id != self.event_id._origin):
            self.line_ids = [Command.clear()]

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].sudo().next_by_code('em.registration') or '/'
        return super().create(vals_list)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_active(self):
        if any(registration.state in HOLDING_STATES for registration in self):
            raise UserError(self.env._('Cancel the registration before deleting it.'))

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    def _em_check_can_confirm(self):
        if not self.env.user.has_group(CONFIRM_GROUP):
            raise AccessError(self.env._('You are not allowed to confirm or decline registrations.'))
        self.check_access('read')

    def _em_quantities(self):
        """{option: quantity} booked by the registration."""
        self.ensure_one()
        wanted = {}
        for line in self.line_ids:
            option = line._em_option()
            wanted[option] = wanted.get(option, 0) + line.quantity
        return wanted

    def _em_check_places(self):
        """Check there is room for registrations that don't hold their places yet."""
        for registration in self.filtered(lambda r: not r.holds_places):
            registration.event_id._em_check_places(registration._em_quantities())

    def action_confirm(self):
        self._em_check_can_confirm()
        registrations = self.sudo().filtered(lambda r: r.state != 'confirmed')
        for registration in registrations:
            if registration.event_id.state == 'cancelled':
                raise UserError(self.env._('The event %s is cancelled.', registration.event_id.name))
            if not registration.line_ids:
                raise UserError(self.env._('Add what %s is booking first.', registration.display_name))
            if not registration.contact_name:
                raise UserError(self.env._('Fill in the contact of %s first.', registration.name))
        registrations._em_check_places()
        registrations._em_confirm()

    def _em_confirm(self):
        """Confirm, make the tickets and email them. Runs as sudo: called once
        the user may confirm, or when the customer has paid."""
        for registration in self.sudo():
            registration._em_set_partner()
            registration.write({
                'state': 'confirmed', 'confirmed_date': fields.Datetime.now(), 'hold_until': False,
                'declined_reason': False,
            })
            registration._em_make_tickets()
            registration._em_send('event_management.mail_template_registration_confirmed')

    def _em_set_partner(self):
        """Give the registration a customer: the one who paid, else the person
        with this email address, else a new contact."""
        self.ensure_one()
        if self.partner_id:
            return
        Partner = self.env['res.partner'].with_company(self.company_id)
        # Not a cart of the website's public user. (_is_anonymous_cart needs a
        # web request, which payments confirmed in the background don't have.)
        order = self.sale_order_ids.filtered(lambda o: o.partner_id != o.website_id.user_id.partner_id)[:1]
        partner = order.partner_id
        email = email_normalize(self.email)
        if not partner and email:
            partner = Partner.search([
                ('email_normalized', '=', email), ('company_id', 'in', (False, self.company_id.id))], limit=1)
        if not partner:
            values = {'name': self.contact_name or self.business_name or self.email, 'email': self.email,
                      'phone': self.phone}
            if self.business_name:
                business = Partner.create({
                    'name': self.business_name, 'is_company': True, 'email': self.email, 'phone': self.phone})
                values['parent_id'] = business.id
            partner = Partner.create(values)
        self.partner_id = partner

    def action_decline(self):
        self._em_check_can_confirm()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Decline Registration'),
            'res_model': 'em.registration.decline.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_registration_ids': [Command.set(self.ids)]},
        }

    def _em_decline(self, reason, send_email=True):
        self._em_check_can_confirm()
        for registration in self.sudo():
            if registration.state not in ('draft', 'submitted'):
                raise UserError(self.env._('Only registrations awaiting confirmation can be declined.'))
            registration.write({'state': 'declined', 'declined_reason': reason})
            if send_email:
                registration._em_send('event_management.mail_template_registration_declined')

    def action_cancel(self):
        self.check_access('write')
        self._em_cancel()

    def _em_cancel(self):
        for registration in self.sudo().filtered(lambda r: r.state != 'cancelled'):
            unpaid = registration.line_ids.sale_line_ids.filtered(lambda line: line.state in ('draft', 'sent'))
            unpaid.with_context(em_keep_registration=True).unlink()
            registration.write({'state': 'cancelled', 'hold_until': False})

    def action_reset(self):
        self.check_access('write')
        for registration in self:
            if registration.state not in ('declined', 'cancelled', 'submitted'):
                raise UserError(self.env._('%s cannot go back to New.', registration.display_name))
        self.write({'state': 'draft'})

    def action_resend_confirmation(self):
        self.check_access('read')
        for registration in self:
            if registration.state != 'confirmed' or not registration.email:
                raise UserError(self.env._('Only confirmed registrations with an email address have tickets to send.'))
            registration.sudo()._em_send('event_management.mail_template_registration_confirmed')
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'type': 'success', 'message': self.env._('The confirmation email is on its way.')},
        }

    def _em_send(self, template_xmlid):
        template = self.env.ref(template_xmlid, raise_if_not_found=False)
        if not template:
            return
        for registration in self.filtered('email'):
            registration._portal_ensure_token()
            template.sudo().send_mail(registration.id)

    def _em_email_action(self):
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Send Email'),
            'res_model': 'mail.compose.message',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_model': 'em.registration',
                'default_res_ids': self.ids,
                'default_composition_mode': 'mass_mail',
                'default_template_id': self.env.ref('event_management.mail_template_event_message').id,
                'default_email_layout_xmlid': 'mail.mail_notification_light',
            },
        }

    def action_send_email(self):
        return self._em_email_action()

    def action_preview(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_url', 'target': 'new', 'url': self.get_portal_url()}

    def action_view_sale_orders(self):
        self.ensure_one()
        action = {
            'type': 'ir.actions.act_window', 'name': self.env._('Online Orders'), 'res_model': 'sale.order',
            'view_mode': 'list,form', 'domain': [('id', 'in', self.sale_order_ids.ids)],
        }
        if len(self.sale_order_ids) == 1:
            action.update(view_mode='form', res_id=self.sale_order_ids.id)
        return action

    # ------------------------------------------------------------------
    # Tickets
    # ------------------------------------------------------------------
    def _em_make_tickets(self):
        """One ticket (with its own barcode) per place booked; vendors get one
        for each stall."""
        for registration in self:
            values = []
            for line in registration.line_ids.filtered(lambda l: l.ticket_id or l.stall_id):
                missing = line.quantity - len(line.attendee_ids)
                if missing < 0:  # booked again for fewer people
                    line.attendee_ids.sorted('is_checked_in')[:-missing].unlink()
                values += [{
                    'registration_id': registration.id, 'line_id': line.id,
                    'name': registration.contact_name or registration.business_name, 'email': registration.email,
                } for _number in range(missing)]
            self.env['em.attendee'].create(values)

    # ------------------------------------------------------------------
    # Website
    # ------------------------------------------------------------------
    @api.model
    def _em_register(self, event, kind, contact, items, people=None):
        """A registration from the website (runs as sudo).

        :param contact: field values given by the visitor
        :param items: {option record: quantity}
        :param people: {ticket record: [{'name', 'email'}, ...]}
        :return: the registration: confirmed when there is nothing to pay,
            'submitted' when we confirm vendors ourselves, else 'pending' until
            it is paid (the caller puts it in the cart).
        """
        event = event.sudo()
        if not (event.attendees_open if kind == 'attendee' else event.vendors_open):
            raise UserError(self.env._('Sorry, registration for this event is closed.'))
        main, stays = event._em_options(kind)
        items = {option: quantity for option, quantity in items.items() if quantity > 0}
        if any(option not in (stays if option._name == 'em.event.accommodation' else main) for option in items):
            raise UserError(self.env._('Sorry, part of your selection is no longer available.'))
        if not any(option._name != 'em.event.accommodation' for option in items):
            raise UserError(self.env._('Choose at least one ticket.') if kind == 'attendee'
                            else self.env._('Choose at least one stall.'))
        event._em_check_places(items)
        registration = self.sudo().create({
            **contact, 'event_id': event.id, 'kind': kind,
            'line_ids': [Command.create({
                OPTION_FIELD_BY_MODEL[option._name]: option.id, 'quantity': quantity,
            }) for option, quantity in items.items()],
        })
        for line in registration.line_ids.filtered('ticket_id'):
            for person in (people or {}).get(line.ticket_id, [])[:line.quantity]:
                self.env['em.attendee'].sudo().create({
                    'registration_id': registration.id, 'line_id': line.id,
                    'name': person.get('name') or registration.contact_name,
                    'email': person.get('email') or registration.email,
                })
        if kind == 'vendor' and not event.vendor_online_purchase:
            registration.state = 'submitted'
            registration._em_send('event_management.mail_template_registration_submitted')
            registration._em_notify_responsible()
        elif registration.currency_id.is_zero(registration.amount_total):
            registration._em_confirm()
        else:
            registration.state = 'pending'
            registration._em_extend_hold()
        return registration

    def _em_notify_responsible(self):
        """Ask the event's Responsible to confirm the vendor."""
        for registration in self.filtered('user_id'):
            registration.activity_schedule(
                'mail.mail_activity_data_todo', user_id=registration.user_id.id,
                summary=self.env._('Confirm or decline this vendor'))

    @api.model
    def _em_hold_minutes(self):
        return max(int(self.env['ir.config_parameter'].sudo().get_param('event_management.hold_minutes') or 30), 5)

    def _em_extend_hold(self):
        self.sudo().hold_until = fields.Datetime.now() + timedelta(minutes=self._em_hold_minutes())

    # ------------------------------------------------------------------
    # Scheduled jobs
    # ------------------------------------------------------------------
    @api.model
    def _cron_release_unpaid(self):
        """Give back the places of carts that were never paid. Orders waiting
        for a payment (e.g. a bank transfer) keep theirs."""
        for registration in self.search([('state', '=', 'pending'), ('hold_until', '<', fields.Datetime.now())]):
            orders = registration.sale_order_ids
            if any(order.state != 'draft' for order in orders) or orders.transaction_ids.filtered(
                    lambda tx: tx.state in ('pending', 'authorized', 'done')):
                continue
            registration._em_cancel()

    @api.model
    def _cron_send_reminders(self):
        days = int(self.env['ir.config_parameter'].sudo().get_param('event_management.reminder_days') or 0)
        if days <= 0:
            return
        now = fields.Datetime.now()
        registrations = self.search([
            ('state', '=', 'confirmed'), ('reminder_sent', '=', False), ('email', '!=', False),
            ('event_id.state', '=', 'confirmed'),
            ('event_date_start', '>', now), ('event_date_start', '<=', now + timedelta(days=days)),
            # someone who registered today has just had their tickets
            ('confirmed_date', '<', now - timedelta(days=1)),
        ])
        for registration in registrations:
            registration._em_send('event_management.mail_template_event_reminder')
            registration.reminder_sent = True


class EmRegistrationLine(models.Model):
    """Something booked: tickets, a stall or accommodation."""
    _name = 'em.registration.line'
    _description = 'Event Registration Line'
    _order = 'registration_id, id'

    registration_id = fields.Many2one('em.registration', string='Registration', required=True, index=True,
                                      ondelete='cascade')
    event_id = fields.Many2one(related='registration_id.event_id', store=True, index=True)
    company_id = fields.Many2one(related='registration_id.company_id', store=True)
    currency_id = fields.Many2one(related='registration_id.currency_id')
    kind = fields.Selection(related='registration_id.kind')
    state = fields.Selection(related='registration_id.state')
    ticket_id = fields.Many2one('em.event.ticket', string='Ticket', index='btree_not_null', ondelete='restrict',
                                domain="[('event_id', '=', event_id)]")
    stall_id = fields.Many2one('em.event.stall', string='Stall', index='btree_not_null', ondelete='restrict',
                               domain="[('event_id', '=', event_id)]")
    accommodation_id = fields.Many2one('em.event.accommodation', string='Accommodation', index='btree_not_null',
                                       ondelete='restrict', domain="[('event_id', '=', event_id)]")
    name = fields.Char('Booked', compute='_compute_from_option', store=True, compute_sudo=True)
    quantity = fields.Integer('Quantity', default=1, required=True)
    price_unit = fields.Monetary('Price', compute='_compute_price_unit', store=True, readonly=False, precompute=True,
                                 compute_sudo=True)
    price_subtotal = fields.Monetary('Untaxed', compute='_compute_totals', store=True, compute_sudo=True)
    price_total = fields.Monetary('Total', compute='_compute_totals', store=True, compute_sudo=True)
    sale_line_ids = fields.One2many('sale.order.line', 'em_registration_line_id', string='Order Lines', copy=False)
    attendee_ids = fields.One2many('em.attendee', 'line_id', string='Tickets')

    _quantity_positive = models.Constraint('CHECK (quantity > 0)', 'Book at least one.')
    _one_option = models.Constraint(
        'CHECK (num_nonnulls(ticket_id, stall_id, accommodation_id) = 1)',
        'Pick a ticket, a stall or accommodation: one per line.')

    def _em_option(self):
        """The ticket, stall or accommodation of the line."""
        self.ensure_one()
        line = self.sudo()
        return line.ticket_id or line.stall_id or line.accommodation_id

    @api.depends(*(f'{name}.name' for name in OPTION_FIELDS))
    def _compute_from_option(self):
        for line in self:
            line.name = line._em_option().name

    @api.depends(*OPTION_FIELDS)
    def _compute_price_unit(self):
        for line in self:
            line.price_unit = line._em_option().price

    @api.depends('price_unit', 'quantity', 'registration_id.company_id', *OPTION_FIELDS)
    def _compute_totals(self):
        for line in self:
            product = line._em_option().product_id
            taxes = product.taxes_id._filter_taxes_by_company(line.registration_id.company_id)
            totals = taxes.compute_all(line.price_unit, line.currency_id, line.quantity, product)
            line.price_subtotal = totals['total_excluded']
            line.price_total = totals['total_included']

    def _em_check_change(self):
        if self.env.su:
            return
        if any(line.registration_id.state not in ('draft', 'submitted') for line in self):
            raise UserError(self.env._(
                'What is booked can only change while the registration is New or Awaiting Confirmation. Cancel it '
                'and set it back to New first.'))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._em_check_change()
        return lines

    def write(self, vals):
        if {'quantity', 'price_unit', *OPTION_FIELDS} & set(vals):
            self._em_check_change()
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_check(self):
        self._em_check_change()

    def _em_removed_from_cart(self):
        """The customer took these out of their cart: drop them, and the rest of
        the registration when no ticket or stall is left."""
        for registration in self.registration_id.filtered(lambda r: r.state == 'pending'):
            (self & registration.line_ids).unlink()
            if not registration.line_ids.filtered(lambda line: line.ticket_id or line.stall_id):
                registration._em_cancel()
            elif not registration.line_ids.sale_line_ids:
                # Only free tickets are left: nothing to pay any more.
                registration._em_confirm()


class EmAttendee(models.Model):
    """A ticket with a barcode: one person attending, or a vendor's stall."""
    _name = 'em.attendee'
    _description = 'Event Attendee'
    _order = 'event_id, name, id'
    _rec_names_search = ['name', 'barcode', 'email']

    name = fields.Char('Name', required=True)
    email = fields.Char('Email')
    registration_id = fields.Many2one('em.registration', string='Registration', required=True, index=True,
                                      ondelete='cascade')
    line_id = fields.Many2one('em.registration.line', string='Booked', required=True, index=True, ondelete='cascade',
                              domain="[('registration_id', '=', registration_id)]")
    ticket_name = fields.Char(related='line_id.name', string='Ticket')
    event_id = fields.Many2one(related='registration_id.event_id', store=True, index=True)
    company_id = fields.Many2one(related='registration_id.company_id', store=True, index=True)
    kind = fields.Selection(related='registration_id.kind', store=True)
    state = fields.Selection(related='registration_id.state', string='Status')
    barcode = fields.Char('Barcode', readonly=True, copy=False, index=True, required=True,
                          default=lambda self: self._em_new_barcode())
    checked_in_date = fields.Datetime('Checked In At', readonly=True, copy=False)
    checked_in_by_id = fields.Many2one('res.users', string='Checked In By', readonly=True, copy=False)
    is_checked_in = fields.Boolean('Checked In', compute='_compute_is_checked_in', store=True)

    _barcode_unique = models.Constraint('unique (barcode)', 'Each ticket has its own barcode.')

    @api.model
    def _em_new_barcode(self):
        # Letters and digits only, not starting with a zero: every scanner reads it the same.
        return 'EVT' + uuid.uuid4().hex[:16].upper()

    @api.depends('checked_in_date')
    def _compute_is_checked_in(self):
        for attendee in self:
            attendee.is_checked_in = bool(attendee.checked_in_date)

    def _em_barcode_url(self, size=200):
        self.ensure_one()
        return (f'{self.registration_id.get_base_url()}/report/barcode/?barcode_type=QR&value={self.barcode}'
                f'&width={size}&height={size}')

    def _em_check_can_check_in(self):
        if not self.env.user.has_group(CHECK_IN_GROUP):
            raise AccessError(self.env._('You are not allowed to check attendees in.'))
        self.check_access('read')

    def action_check_in(self):
        self._em_check_can_check_in()
        for attendee in self.sudo():
            if attendee.state != 'confirmed':
                raise UserError(self.env._('The registration of %s is not confirmed.', attendee.name))
        self.sudo()._em_check_in(self.env.user)

    def _em_check_in(self, user=None):
        self.filtered(lambda a: not a.checked_in_date).write({
            'checked_in_date': fields.Datetime.now(), 'checked_in_by_id': user.id if user else False})

    def action_undo_check_in(self):
        self._em_check_can_check_in()
        self.sudo().write({'checked_in_date': False, 'checked_in_by_id': False})


class EmRegistrationDeclineWizard(models.TransientModel):
    _name = 'em.registration.decline.wizard'
    _description = 'Decline Registrations'

    registration_ids = fields.Many2many('em.registration', string='Registrations', required=True)
    reason = fields.Text('Reason', help='Included in the email.')
    send_email = fields.Boolean('Email Them', default=True)

    def action_decline(self):
        self.registration_ids._em_decline(self.reason, self.send_email)
        return {'type': 'ir.actions.act_window_close'}
