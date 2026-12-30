from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import float_compare

GROUP_USER = 'advanced_travel.group_travel_user'
# Fixed lists: the approval code depends on them (CLAUDE.md > Choice fields).
TRIP_TYPES = [('domestic', 'Domestic'), ('international', 'International')]
OUTCOMES = [
    ('none', 'No Approval Needed'),
    ('manager', 'Approval by a Manager'),
    ('people', 'Approval by Named People'),
    ('blocked', 'Not Allowed'),
]
MANAGER_LEVELS = [
    ('1', '1st Up Manager'),
    ('2', '2nd Up Manager'),
    ('3', '3rd Up Manager'),
    ('4', '4th Up Manager'),
]


class TravelRule(models.Model):
    """One line of the travel policy: conditions and who approves.

    A standard rule matches when any booking and any traveller meet its
    conditions; of all matching ones the strictest outcome applies. An
    exception only matches when every booking and every traveller meet them, and
    then replaces the standard rules.
    """
    _name = 'travel.rule'
    _description = 'Travel Approval Rule'
    _inherit = ['hr.mixin', 'mail.thread']
    _order = 'is_exception desc, sequence, id'

    name = fields.Char(string='Rule', required=True, tracking=True)
    sequence = fields.Integer(default=10, help='When several exceptions match a trip, the lowest number applies.')
    active = fields.Boolean(default=True, tracking=True)
    company_id = fields.Many2one('res.company', string='Company', index=True, tracking=True,
                                 help='Leave empty to apply the rule in every company.')
    currency_id = fields.Many2one('res.currency', compute='_compute_currency_id')
    is_exception = fields.Boolean(
        string='Date-Based Exception', tracking=True,
        help='Replaces the standard rules for trips that meet every condition, between its travel dates.')
    note = fields.Text(string='Notes')

    # Conditions; empty means any.
    amount_from = fields.Monetary(string='Cost Over', tracking=True,
                                  help='Matches trips that cost more than this. 0: from the first dollar.')
    amount_to = fields.Monetary(string='Cost Up To', tracking=True,
                                help='Matches trips that cost this or less. 0: no upper limit.')
    per_traveller = fields.Boolean(string='Amounts per Traveller', tracking=True,
                                   help="Compare the trip's cost divided by its number of travellers.")
    trip_type = fields.Selection(TRIP_TYPES, string='Domestic / International', tracking=True)
    match_flight = fields.Boolean(string='Flights', tracking=True)
    match_hotel = fields.Boolean(string='Hotels', tracking=True)
    match_car = fields.Boolean(string='Cars', tracking=True)
    upgrades_only = fields.Boolean(string='Cabin Upgrades Only', tracking=True,
                                   help='Only flights in a cabin class that counts as an upgrade.')
    employee_ids = fields.Many2many('hr.employee', string='Travellers')
    department_ids = fields.Many2many('hr.department', string='Departments',
                                      help='Travellers in these departments or the ones under them.')
    employee_type = fields.Selection(
        selection=lambda self: self.env['hr.version']._fields['employee_type']._description_selection(self.env),
        string='Worker Type', tracking=True)
    country_ids = fields.Many2many('res.country', string='Destination Countries')
    destination = fields.Char(
        string='Destination Contains', tracking=True,
        help='Words to find in the destination, separated by commas. One of them is enough.')
    date_from = fields.Date(string='Travel From', tracking=True)
    date_to = fields.Date(string='Travel To', tracking=True)

    outcome = fields.Selection(OUTCOMES, string='Outcome', required=True, default='manager', tracking=True)
    manager_level = fields.Selection(MANAGER_LEVELS, string='Approved By', default='1', tracking=True)
    approver_ids = fields.Many2many(
        'res.users', string='Approvers', domain=lambda self: [
            ('all_group_ids', 'in', self.env.ref(GROUP_USER).ids)],
        help='Every one of them has to approve.')

    @api.depends('company_id')
    @api.depends_context('company')
    def _compute_currency_id(self):
        for rule in self:
            rule.currency_id = (rule.company_id or self.env.company).currency_id

    @api.constrains('amount_from', 'amount_to')
    def _check_amounts(self):
        for rule in self:
            if rule.amount_from < 0 or rule.amount_to < 0:
                raise ValidationError(_('The amounts of "%s" cannot be negative.', rule.name))
            if rule.amount_to and rule.amount_to <= rule.amount_from:
                raise ValidationError(_('"Cost Up To" of "%s" must be more than "Cost Over".', rule.name))

    @api.constrains('date_from', 'date_to', 'is_exception')
    def _check_dates(self):
        for rule in self:
            if rule.is_exception and not (rule.date_from and rule.date_to):
                raise ValidationError(_('The exception "%s" needs a first and a last travel date.', rule.name))
            if rule.date_from and rule.date_to and rule.date_to < rule.date_from:
                raise ValidationError(_('The last travel date of "%s" is before the first.', rule.name))

    @api.constrains('outcome', 'manager_level', 'approver_ids')
    def _check_outcome(self):
        for rule in self:
            if rule.outcome == 'manager' and not rule.manager_level:
                raise ValidationError(_('Choose which manager approves in "%s".', rule.name))
            if rule.outcome == 'people':
                if not rule.approver_ids:
                    raise ValidationError(_('Choose who approves in "%s".', rule.name))
                outsiders = rule.approver_ids.filtered(lambda u: not u.has_group(GROUP_USER))
                if outsiders:
                    raise ValidationError(_('%s cannot open Travel: give them a Travel permission first.',
                                            ', '.join(outsiders.mapped('name'))))

    # ------------------------------------------------------------------
    # Matching
    # ------------------------------------------------------------------
    def _booking_types(self):
        self.ensure_one()
        return {kind for kind in ('flight', 'hotel', 'car') if self['match_%s' % kind]}

    def _matches_destination(self, place, country):
        self.ensure_one()
        if self.country_ids and country not in self.country_ids:
            return False
        words = [word.strip().lower() for word in (self.destination or '').split(',') if word.strip()]
        return not words or any(word in (place or '').lower() for word in words)

    def _matches_dates(self, start, end):
        self.ensure_one()
        if self.is_exception:
            return self.date_from <= start and end <= self.date_to
        return not (self.date_from and end < self.date_from) and not (self.date_to and start > self.date_to)

    def _matches_booking(self, booking):
        self.ensure_one()
        types = self._booking_types()
        if types and booking.booking_type not in types:
            return False
        if self.upgrades_only and not (booking.booking_type == 'flight' and booking.cabin_class_id.is_upgrade):
            return False
        return (self._matches_dates(booking.date_from, booking.date_to or booking.date_from)
                and self._matches_destination(booking.destination, booking.country_id))

    def _matches_employee(self, employee):
        self.ensure_one()
        if self.employee_ids and employee not in self.employee_ids:
            return False
        if self.employee_type and employee.employee_type != self.employee_type:
            return False
        if self.department_ids:
            departments = self.env['hr.department'].search([('id', 'child_of', self.department_ids.ids)])
            return employee.department_id in departments
        return True

    def _matches(self, trip):
        """Whether the rule applies to ``trip`` (both in sudo)."""
        self.ensure_one()
        amount = trip.estimated_cost
        if self.per_traveller:
            amount /= len(trip.traveller_ids) or 1
        rounding = trip.currency_id.rounding or 0.01
        if self.amount_from and float_compare(amount, self.amount_from, precision_rounding=rounding) <= 0:
            return False
        if self.amount_to and float_compare(amount, self.amount_to, precision_rounding=rounding) > 0:
            return False
        if self.trip_type and trip._get_trip_type() != self.trip_type:
            return False
        test = all if self.is_exception else any
        if not test(self._matches_employee(employee) for employee in trip._travellers()):
            return False
        if self.is_exception and not (self._matches_dates(trip.date_from, trip.date_to)
                                      and self._matches_destination(trip.destination, trip.country_id)):
            return False
        bookings = trip._active_bookings()
        return bool(bookings) and test(self._matches_booking(booking) for booking in bookings)

    @api.model
    def _rules_for(self, trip):
        """The rules that decide a trip: the first matching exception, else
        every matching standard rule."""
        rules = self.sudo().search([('company_id', 'in', [False, trip.company_id.id])])
        matching = rules.filtered(lambda rule: rule._matches(trip))
        exceptions = matching.filtered('is_exception')
        return exceptions[:1] or matching

    def _outcome_label(self):
        self.ensure_one()
        if self.outcome == 'manager':
            return dict(self._fields['manager_level']._description_selection(self.env))[self.manager_level]
        if self.outcome == 'people':
            return ', '.join(self.approver_ids.mapped('name'))
        return dict(self._fields['outcome']._description_selection(self.env))[self.outcome]
