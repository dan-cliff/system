from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from .travel_booking import HELD_STATES
from .travel_rule import MANAGER_LEVELS, TRIP_TYPES

GROUP_ADMIN = 'advanced_travel.group_travel_admin'
GROUP_APPROVE = 'advanced_travel.group_trip_approve'
GROUP_APPROVE_ANY = 'advanced_travel.group_trip_approve_any'
UP_MANAGERS = len(MANAGER_LEVELS)

# The workflow, which code depends on (CLAUDE.md > Choice fields).
TRIP_STATES = [
    ('draft', 'Draft'),
    ('submitted', 'Awaiting Approval'),
    ('approved', 'Approved'),
    ('booked', 'Booked'),
    ('completed', 'Completed'),
    ('refused', 'Refused'),
    ('cancelled', 'Cancelled'),
]
EDITABLE_STATES = ('draft', 'refused')
# What was approved can't change without going through the rules again.
LOCKED_FIELDS = {
    'name', 'purpose_id', 'requester_id', 'traveller_ids', 'company_id', 'destination', 'country_id',
    'date_from', 'date_to', 'booking_ids',
}
# Only the workflow writes these (it runs as sudo).
WORKFLOW_FIELDS = {
    'state', 'approval_ids', 'policy_note', 'submitted_date', 'approved_date', 'refused_reason', 'reference',
    'price_recheck',
}


class TravelTrip(models.Model):
    _name = 'travel.trip'
    _description = 'Trip'
    _inherit = ['hr.mixin', 'mail.thread', 'mail.activity.mixin']
    _order = 'date_from desc, id desc'
    _mail_post_access = 'read'
    _rec_names_search = ['name', 'reference', 'destination']

    reference = fields.Char(string='Reference', readonly=True, copy=False, index='trigram',
                            default=lambda self: _('New'))
    name = fields.Char(string='Trip', required=True, tracking=True)
    purpose_id = fields.Many2one('travel.purpose', string='Purpose', required=True, tracking=True)
    note = fields.Text(string='Notes')
    requester_id = fields.Many2one('res.users', string='Requested By', required=True, index=True, tracking=True,
                                   default=lambda self: self.env.user)
    traveller_ids = fields.Many2many(
        'hr.employee', 'travel_trip_traveller_rel', 'trip_id', 'employee_id', string='Travellers',
        required=True, tracking=True, default=lambda self: self.env.user.employee_id)
    traveller_count = fields.Integer(string='Number of Travellers', compute='_compute_traveller_count', store=True)
    involved_user_ids = fields.Many2many(
        'res.users', 'travel_trip_involved_rel', 'trip_id', 'user_id', string='Also Visible To',
        help='People who can open this trip and its files, besides the travellers, requester and approvers.')
    company_id = fields.Many2one('res.company', string='Company', required=True, index=True, tracking=True,
                                 default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id', string='Currency')
    destination = fields.Char(string='Destination', required=True, tracking=True)
    country_id = fields.Many2one('res.country', string='Destination Country', required=True, tracking=True,
                                 default=lambda self: self.env.company.country_id)
    date_from = fields.Date(string='First Travel Day', required=True, tracking=True)
    date_to = fields.Date(string='Last Travel Day', required=True, tracking=True)
    trip_type = fields.Selection(TRIP_TYPES, string='Domestic / International',
                                 compute='_compute_trip_type', store=True)
    booking_ids = fields.One2many('travel.booking', 'trip_id', string='Bookings', copy=True)
    estimated_cost = fields.Monetary(string='Estimated Cost', compute='_compute_estimated_cost', store=True,
                                     tracking=True)
    state = fields.Selection(TRIP_STATES, string='Status', default='draft', required=True, readonly=True,
                             copy=False, tracking=True, index=True)
    approval_ids = fields.One2many('travel.approval', 'trip_id', string='Approvals', readonly=True, copy=False)
    ticket_ids = fields.Many2many('ir.attachment', string='Tickets', compute='_compute_ticket_ids')
    policy_note = fields.Text(string='Rules Applied', readonly=True, copy=False)
    policy_preview = fields.Text(string='Approval Needed', compute='_compute_policy_preview')
    price_recheck = fields.Boolean(
        string='Price Being Approved Again', readonly=True, copy=False,
        help='The booking desk found a higher price, and follows the trip until it is decided.')
    submitted_date = fields.Datetime(string='Submitted On', readonly=True, copy=False)
    approved_date = fields.Datetime(string='Approved On', readonly=True, copy=False)
    refused_reason = fields.Text(string='Refusal Reason', readonly=True, copy=False)
    can_approve = fields.Boolean(compute='_compute_permissions')
    can_manage = fields.Boolean(compute='_compute_permissions')

    # ------------------------------------------------------------------
    # Computes and checks
    # ------------------------------------------------------------------
    @api.depends('reference', 'name')
    def _compute_display_name(self):
        for trip in self:
            if trip.reference and trip.reference != _('New'):
                trip.display_name = '%s %s' % (trip.reference, trip.name or '')
            else:
                trip.display_name = trip.name or _('New Trip')

    @api.depends('traveller_ids')
    def _compute_traveller_count(self):
        for trip in self:
            trip.traveller_count = len(trip.traveller_ids)

    def _active_bookings(self):
        return self.booking_ids.filtered(lambda booking: booking._is_active())

    @api.depends('booking_ids.estimated_cost', 'booking_ids.state')
    def _compute_estimated_cost(self):
        for trip in self:
            trip.estimated_cost = sum(trip._active_bookings().mapped('estimated_cost'))

    @api.depends('booking_ids.ticket_ids')
    def _compute_ticket_ids(self):
        for trip in self:
            trip.ticket_ids = trip.booking_ids.ticket_ids

    def _travellers(self):
        """The travellers in sudo; as saved records, also in a form being edited."""
        return self.sudo().traveller_ids._origin

    def _get_trip_type(self):
        """International when the trip or one of its bookings leaves the home
        country of a traveller: their work address, else their company's. An
        unknown home country counts as international, the stricter answer."""
        self.ensure_one()
        trip = self.sudo()
        bookings = trip._active_bookings()
        countries = trip.country_id | bookings.country_id | bookings.origin_country_id
        for employee in trip._travellers():
            home = employee.address_id.country_id or employee.company_id.country_id
            if not home or countries - home:
                return 'international'
        return 'domestic'

    @api.depends('traveller_ids', 'country_id', 'booking_ids.country_id', 'booking_ids.origin_country_id',
                 'booking_ids.state')
    def _compute_trip_type(self):
        for trip in self:
            trip.trip_type = trip._get_trip_type() if trip.country_id and trip.traveller_ids else False

    @api.depends('state', 'traveller_ids', 'requester_id', 'company_id', 'country_id', 'destination',
                 'date_from', 'date_to', 'estimated_cost', 'booking_ids.booking_type', 'booking_ids.date_from',
                 'booking_ids.date_to', 'booking_ids.cabin_class_id', 'booking_ids.destination',
                 'booking_ids.country_id', 'booking_ids.origin_country_id')
    def _compute_policy_preview(self):
        """Tell the requester who will have to approve before they submit."""
        for trip in self:
            ready = (trip.state in EDITABLE_STATES and trip.traveller_ids and trip.country_id and trip.date_from
                     and trip.date_to and trip._active_bookings() and all(trip._active_bookings().mapped('date_from')))
            if not ready:
                trip.policy_preview = False
                continue
            policy = trip.sudo()._evaluate_policy()
            if policy['blocked']:
                trip.policy_preview = _('Not allowed: %s', ', '.join(policy['blocked'].mapped('name')))
            elif not policy['approvals']:
                trip.policy_preview = _('No approval needed.')
            else:
                trip.policy_preview = '\n'.join(approval['route'] for approval in policy['approvals'])

    @api.depends_context('uid')
    @api.depends('state', 'approval_ids.state', 'requester_id', 'traveller_ids')
    def _compute_permissions(self):
        for trip in self:
            trip.can_approve = trip.state == 'submitted' and bool(trip._decidable_approvals())
            trip.can_manage = trip._user_can_manage()

    @api.constrains('traveller_ids')
    def _check_travellers(self):
        if any(not trip.traveller_ids for trip in self):
            raise ValidationError(_('Choose who is travelling.'))

    @api.constrains('date_from', 'date_to')
    def _check_booking_dates(self):
        for trip in self:
            if trip.date_to < trip.date_from:
                raise ValidationError(_('The last travel day is before the first.'))
            for booking in trip._active_bookings():
                if booking.date_from < trip.date_from or (booking.date_to or booking.date_from) > trip.date_to:
                    raise ValidationError(_('%s is outside the travel days of the trip.', booking.display_name))

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not self.env.su:
                for name in WORKFLOW_FIELDS:
                    vals.pop(name, None)
            if not vals.get('reference') or vals['reference'] == _('New'):
                vals['reference'] = self.env['ir.sequence'].sudo().next_by_code('travel.trip') or _('New')
        trips = super().create(vals_list)
        trips._subscribe_involved()
        return trips

    def write(self, vals):
        if not self.env.su:
            if WORKFLOW_FIELDS & set(vals):
                raise AccessError(_('Use the buttons on the trip to change its status.'))
            if LOCKED_FIELDS & set(vals):
                self._check_editable()
        travellers = {trip: trip.sudo().traveller_ids for trip in self} if 'traveller_ids' in vals else {}
        result = super().write(vals)
        for trip, before in travellers.items():
            if trip.sudo().traveller_ids != before:
                # Whatever is booked has to be changed with the supplier.
                trip.sudo().booking_ids.filtered(lambda booking: booking.state == 'booked').state = 'change'
        if 'date_to' in vals:
            # One-way flights last until the end of the trip.
            self.booking_ids._sync_presence()
        if {'traveller_ids', 'requester_id', 'involved_user_ids'} & set(vals):
            self._subscribe_involved()
        return result

    @api.ondelete(at_uninstall=False)
    def _unlink_only_unused(self):
        if any(trip.state in ('submitted', 'approved', 'booked', 'completed') for trip in self):
            raise UserError(_('Cancel the trip before deleting it.'))
        if any(booking.state in HELD_STATES for booking in self.sudo().booking_ids):
            raise UserError(_('The booking desk first has to cancel what is booked for this trip.'))

    def _check_editable(self):
        locked = self.filtered(lambda trip: trip.state not in EDITABLE_STATES)
        if locked:
            raise UserError(_('%s can no longer be changed. Use "Change Trip" first: it will be approved again.',
                              ', '.join(locked.mapped('display_name'))))

    def _subscribe_involved(self):
        for trip in self.sudo():
            users = trip.requester_id | trip.traveller_ids.user_id | trip.involved_user_ids
            trip.message_subscribe(partner_ids=users.partner_id.ids)

    # ------------------------------------------------------------------
    # Who may do what
    # ------------------------------------------------------------------
    def _is_requester(self, user=None):
        self.ensure_one()
        user = user or self.env.user
        return user in (self.sudo().requester_id | self.sudo().create_uid)

    def _user_can_manage(self):
        """Whether the user may submit, change or cancel the trip."""
        self.ensure_one()
        return not self.id or self._is_requester() or self.has_access('write')

    def _check_can_manage(self):
        for trip in self:
            trip.check_access('read')
            if not trip._user_can_manage():
                raise AccessError(_('Only its requester can change %s.', trip.display_name))

    def _may_approve(self, user):
        """Nobody approves a trip they requested or travel on, except Travel
        Administrators when Settings allows it."""
        self.ensure_one()
        trip = self.sudo()
        if not (trip._is_requester(user) or user in trip._travellers().user_id):
            return True
        return trip.company_id.travel_admin_self_approval and user.has_group(GROUP_ADMIN)

    def _decidable_approvals(self):
        """The waiting approvals the current user may decide."""
        self.ensure_one()
        user = self.env.user
        waiting = self.sudo().approval_ids.filtered(lambda approval: approval.state == 'pending')
        if not waiting or not self._may_approve(user):
            return waiting.browse()
        if user.has_group(GROUP_APPROVE_ANY):
            return waiting
        return waiting.filtered(lambda approval: approval.approver_id == user)

    # ------------------------------------------------------------------
    # Policy
    # ------------------------------------------------------------------
    @api.model
    def _manager_chain(self, employee):
        chain = self.env['hr.employee'].sudo()
        manager = employee.sudo().parent_id
        while manager and len(chain) < UP_MANAGERS and manager not in chain and manager != employee:
            chain |= manager
            manager = manager.parent_id
        return chain

    def _find_manager(self, employee, level):
        """The traveller's manager ``level`` steps up, or the next one up who may
        approve. With fewer managers than that, the highest one."""
        self.ensure_one()
        chain = self._manager_chain(employee)
        for manager in chain[max(min(level, len(chain)) - 1, 0):]:
            user = manager.user_id
            if user.active and user.has_group(GROUP_APPROVE) and self._may_approve(user):
                return user
        return self.env['res.users']

    def _evaluate_policy(self):
        """Work out what the Approval Rules ask of the trip (sudo).

        :return: ``rules`` that apply, ``blocked`` ones that forbid it, and
            ``approvals``: values of the approvals it needs, none if none are.
        """
        self.ensure_one()
        trip = self
        rules = self.env['travel.rule']._rules_for(trip)
        result = {'rules': rules, 'blocked': rules.filtered(lambda rule: rule.outcome == 'blocked'), 'approvals': []}
        if result['blocked']:
            return result
        levels = [int(rule.manager_level) for rule in rules if rule.outcome == 'manager']
        if not rules:
            # A gap in the rules never lets a trip through.
            levels = [1]
        approvals, no_approver = {}, []
        if levels:
            label = dict(self.env['travel.rule']._fields['manager_level']._description_selection(self.env))[
                str(max(levels))]
            for employee in trip._travellers():
                user = trip._find_manager(employee, max(levels))
                if user:
                    approvals.setdefault(user, _('%(approver)s, for %(traveller)s (%(level)s)', approver=user.name,
                                                 traveller=employee.name, level=label))
                else:
                    no_approver.append(_('%(level)s of %(traveller)s', level=label, traveller=employee.name))
        for rule in rules.filtered(lambda rule: rule.outcome == 'people'):
            for user in rule.approver_ids:
                if user.active and trip._may_approve(user):
                    approvals.setdefault(user, _('%(approver)s (%(rule)s)', approver=user.name, rule=rule.name))
                else:
                    no_approver.append(_('%(approver)s (%(rule)s)', approver=user.name, rule=rule.name))
        result['approvals'] = [{'approver_id': user.id, 'route': route} for user, route in approvals.items()]
        if no_approver:
            result['approvals'].append({
                'approver_id': False,
                'route': _('Anyone who can approve any trip, as these cannot approve it: %s', '; '.join(no_approver)),
            })
        return result

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    def action_submit(self):
        self._check_can_manage()
        for trip in self:
            if trip.state not in EDITABLE_STATES:
                raise UserError(_('%s has already been submitted.', trip.display_name))
            if not trip._active_bookings():
                raise UserError(_('Add the flights, hotels or cars %s needs before submitting it.', trip.display_name))
            if any(trip.currency_id.is_zero(booking.estimated_cost) for booking in trip._active_bookings()):
                raise UserError(_('Enter the estimated cost of every booking of %s before submitting it.',
                                  trip.display_name))
        for trip in self.sudo():
            trip._submit()
        return True

    def _submit(self):
        self.ensure_one()
        self._compute_trip_type()
        policy = self._evaluate_policy()
        if policy['blocked']:
            raise UserError(_('%(trip)s is not allowed by the travel rules: %(rules)s', trip=self.display_name,
                              rules=', '.join(policy['blocked'].mapped('name'))))
        if any(not approval['approver_id'] for approval in policy['approvals']) and not self._any_approvers():
            raise UserError(_('Nobody can approve %s: the managers are missing, travel on it or cannot approve trips. '
                              'Ask a Travel Administrator to give someone the "Trips: Approve Any" permission.',
                              self.display_name))
        self.approval_ids.unlink()
        rules = policy['rules']
        self.write({
            'state': 'submitted', 'submitted_date': fields.Datetime.now(), 'approved_date': False,
            'refused_reason': False,
            'policy_note': '\n'.join('%s: %s' % (rule.name, rule._outcome_label()) for rule in rules)
                           or _('No rule matched: the 1st Up Manager approves.'),
            'approval_ids': [(0, 0, values) for values in policy['approvals']],
        })
        if self.approval_ids:
            self._schedule_approval_activities()
        else:
            self._approve_trip(_('Approved without approval by the rule: %s', ', '.join(rules.mapped('name'))))

    def _any_approvers(self):
        """The users who can approve any trip, and this one."""
        self.ensure_one()
        users = self.env['res.users'].sudo().search([
            ('all_group_ids', 'in', self.env.ref(GROUP_APPROVE_ANY).ids),
            ('company_ids', 'in', self.company_id.ids), ('share', '=', False)])
        return users.filtered(self._may_approve)

    def _schedule_approval_activities(self):
        for approval in self.approval_ids:
            for user in approval.approver_id or self._any_approvers():
                self.activity_schedule('advanced_travel.mail_activity_trip_approval', user_id=user.id,
                                       summary=_('Approve the trip of %s', ', '.join(self.traveller_ids.mapped('name'))))

    def _close_approval_activities(self, users=None, feedback=None):
        activity_type = self.env.ref('advanced_travel.mail_activity_trip_approval')
        activities = self.sudo().activity_ids.filtered(
            lambda activity: activity.activity_type_id == activity_type and (not users or activity.user_id in users))
        if feedback:
            activities.action_feedback(feedback=feedback)
        else:
            activities.unlink()

    def _check_can_approve(self):
        for trip in self:
            trip.check_access('read')
            if trip.state != 'submitted':
                raise UserError(_('%s is not waiting for approval.', trip.display_name))
            if not trip._decidable_approvals():
                raise UserError(_('You cannot approve or refuse %s.', trip.display_name))

    def action_approve(self):
        self._check_can_approve()
        user = self.env.user
        for trip in self:
            approvals = trip._decidable_approvals()
            approvals.write({'state': 'approved', 'decided_by_id': user.id, 'decided_date': fields.Datetime.now()})
            trip = trip.sudo()
            trip._close_approval_activities(user, feedback=_('Approved'))
            waiting = trip.approval_ids.filtered(lambda approval: approval.state == 'pending')
            if not waiting:
                trip._approve_trip(_('Approved by %s.', ', '.join(trip.approval_ids.decided_by_id.mapped('name'))))
            else:
                trip.message_post(body=_('Approved by %s, waiting for the other approvals.', user.name))
        return True

    def _approve_trip(self, message):
        self.ensure_one()
        self.write({'state': 'approved', 'approved_date': fields.Datetime.now(), 'price_recheck': False})
        self._close_approval_activities()
        self._notify_requester(message)
        # After a change that left everything as booked.
        self._update_booked()

    def _update_booked(self):
        """Booked once every booking is; back to Approved when one no longer is."""
        for trip in self.filtered(lambda trip: trip.state in ('approved', 'booked')):
            active = trip._active_bookings()
            booked = bool(active) and all(booking.state == 'booked' for booking in active)
            if booked and trip.state == 'approved':
                trip.state = 'booked'
                partners = (trip.requester_id | trip.traveller_ids.user_id).partner_id - self.env.user.partner_id
                trip.message_post(
                    body=_('Everything is booked. The tickets are on the trip.'), message_type='notification',
                    subtype_xmlid='mail.mt_note', partner_ids=partners.ids)
            elif not booked and trip.state == 'booked':
                trip.state = 'approved'

    @api.model
    def _cron_complete(self):
        self.search([('state', '=', 'booked'), ('date_to', '<', fields.Date.today())]).write({'state': 'completed'})

    def action_refuse(self):
        self._check_can_approve()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Refuse Trip'),
            'res_model': 'travel.refuse.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_trip_ids': self.ids},
        }

    def _do_refuse(self, reason):
        self._check_can_approve()
        user = self.env.user
        for trip in self:
            trip._decidable_approvals().write({
                'state': 'refused', 'decided_by_id': user.id, 'decided_date': fields.Datetime.now()})
            trip = trip.sudo()
            trip.write({'state': 'refused', 'refused_reason': reason})
            trip._close_approval_activities()
            trip._notify_requester(_('Refused by %(user)s: %(reason)s', user=user.name, reason=reason))
        return True

    def action_change(self):
        """Back to draft; submitting again goes through the rules again."""
        self._check_can_manage()
        if any(trip.state not in ('submitted', 'approved', 'booked', 'cancelled') for trip in self):
            raise UserError(_('This trip can already be changed, or is completed.'))
        for booking in self.filtered(lambda trip: trip.state == 'cancelled').sudo().booking_ids:
            if booking.state == 'to_cancel':
                booking.state = 'change'
            elif booking.state == 'cancelled':
                # Wanted again: a new booking for the desk.
                booking.write({'state': 'to_book', 'reference': False, 'actual_cost': 0, 'booked_by_id': False,
                               'booked_date': False})
        self._reopen('draft')
        return True

    def action_cancel(self):
        self._check_can_manage()
        if any(trip.state == 'cancelled' for trip in self):
            raise UserError(_('This trip is already cancelled.'))
        if any(trip.state == 'completed' for trip in self):
            raise UserError(_('This trip is completed.'))
        self._reopen('cancelled')
        # The booking desk still has to cancel these with the supplier.
        self.sudo().booking_ids.filtered(lambda booking: booking.state in ('booked', 'change')).state = 'to_cancel'
        return True

    def _log_decisions(self):
        """Submitting again replaces the approvals: keep who decided in the chatter."""
        for trip in self:
            decided = trip.approval_ids.filtered(lambda approval: approval.state != 'pending')
            if decided:
                trip.message_post(body=Markup('<p>%s</p><ul>%s</ul>') % (
                    _('Earlier decisions:'), Markup('').join(
                        Markup('<li>%s</li>') % trip.env._(
                            '%(user)s, %(date)s: %(route)s', user=approval.decided_by_id.name, route=approval.route,
                            date=fields.Datetime.context_timestamp(trip, approval.decided_date).strftime(
                                '%d/%m/%Y %H:%M'))
                        for approval in decided)))

    def _reopen(self, state):
        for trip in self.sudo():
            trip._log_decisions()
            trip._close_approval_activities()
            trip.approval_ids.filtered(lambda approval: approval.state == 'pending').unlink()
            trip.write({'state': state, 'approved_date': False, 'price_recheck': False})

    def _notify_requester(self, message):
        self.ensure_one()
        partners = (self.requester_id | self.create_uid).partner_id - self.env.user.partner_id
        self.message_post(body=escape(message), message_type='notification', subtype_xmlid='mail.mt_note',
                          partner_ids=partners.ids)
