from odoo import api, fields, models
from odoo.exceptions import ValidationError


class EmEventOptionMixin(models.AbstractModel):
    """Something people can book at an event: a ticket, a stall or a place to
    stay. ``_em_line_field`` is its field on the registration lines and
    ``_em_product_xmlid`` the product it is sold as unless another is picked."""
    _name = 'em.event.option.mixin'
    _description = 'Event Option'
    _order = 'sequence, id'
    _em_line_field = None
    _em_product_xmlid = None

    def _default_product_id(self):
        return self.env.ref(self._em_product_xmlid, raise_if_not_found=False) if self._em_product_xmlid else False

    name = fields.Char('Name', required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    event_id = fields.Many2one('em.event', string='Event', required=True, index=True, ondelete='cascade')
    company_id = fields.Many2one(related='event_id.company_id', store=True)
    currency_id = fields.Many2one(related='event_id.currency_id')
    description = fields.Char('Description', translate=True)
    price = fields.Monetary('Price', help='0 is free. Tax is worked out from the product.')
    product_id = fields.Many2one(
        'product.product', string='Product', required=True, ondelete='restrict',
        domain="[('type', '=', 'service')]", default=_default_product_id,
        help='What it is sold and invoiced as: decides the income account and tax.')
    quantity = fields.Integer('Available', help='How many can be booked. 0 is no limit.')
    booked = fields.Integer('Booked', compute='_compute_booked',
                            help='Confirmed, awaiting confirmation, or held while someone pays.')
    remaining = fields.Integer('Remaining', compute='_compute_booked')
    is_sold_out = fields.Boolean('Sold Out', compute='_compute_booked')

    _price_positive = models.Constraint('CHECK (price >= 0)', 'The price cannot be negative.')
    _quantity_positive = models.Constraint('CHECK (quantity >= 0)', 'The quantity available cannot be negative.')

    @api.depends('quantity')
    def _compute_booked(self):
        field = self._em_line_field
        counts = {}
        if self.ids:
            counts = {option.id: total for option, total in self.env['em.registration.line'].sudo()._read_group(
                [(field, 'in', self.ids), ('registration_id.holds_places', '=', True)], [field], ['quantity:sum'])}
        for option in self:
            option.booked = counts.get(option.id, 0)
            option.remaining = max(option.quantity - option.booked, 0) if option.quantity else 0
            option.is_sold_out = bool(option.quantity) and not option.remaining

    @api.depends('name', 'event_id.name')
    @api.depends_context('em_option_full_name')
    def _compute_display_name(self):
        for option in self:
            option.display_name = (
                f'{option.event_id.name} – {option.name}' if self.env.context.get('em_option_full_name')
                else option.name)

    def _em_price_with_tax(self):
        """The price a customer pays for one, tax included."""
        self.ensure_one()
        option = self.sudo()
        taxes = option.product_id.taxes_id._filter_taxes_by_company(option.company_id)
        return taxes.compute_all(option.price, option.currency_id, 1, option.product_id)['total_included']

    def _em_max_per_order(self):
        """The most the website offers in one registration."""
        self.ensure_one()
        return min(self.remaining, 20) if self.quantity else 20


class EmEventTicket(models.Model):
    _name = 'em.event.ticket'
    _description = 'Event Ticket Type'
    _inherit = 'em.event.option.mixin'
    _em_line_field = 'ticket_id'
    _em_product_xmlid = 'event_management.product_event_ticket'

    name = fields.Char('Ticket')
    sale_end = fields.Datetime('Available Until', help='Early bird tickets, for example. Empty: until registration closes.')

    def _em_on_sale(self):
        self.ensure_one()
        return self.active and (not self.sale_end or self.sale_end >= fields.Datetime.now())


class EmEventStall(models.Model):
    _name = 'em.event.stall'
    _description = 'Event Stall Type'
    _inherit = 'em.event.option.mixin'
    _em_line_field = 'stall_id'
    _em_product_xmlid = 'event_management.product_event_stall'

    name = fields.Char('Stall')
    size = fields.Char('Size', help='E.g. 3 m × 3 m.')
    has_power = fields.Boolean('Power Included')

    def _em_on_sale(self):
        self.ensure_one()
        return self.active


class EmEventAccommodation(models.Model):
    _name = 'em.event.accommodation'
    _description = 'Event Accommodation'
    _inherit = 'em.event.option.mixin'
    _em_line_field = 'accommodation_id'
    _em_product_xmlid = 'event_management.product_event_accommodation'

    name = fields.Char('Accommodation')
    price = fields.Monetary(help='For the whole stay. 0 is free. Tax is worked out from the product.')
    sleeps = fields.Integer('Sleeps', default=2)
    date_from = fields.Date('Check In')
    date_to = fields.Date('Check Out')
    for_attendees = fields.Boolean('For Attendees', default=True)
    for_vendors = fields.Boolean('For Vendors', default=True)

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for option in self:
            if option.date_from and option.date_to and option.date_to < option.date_from:
                raise ValidationError(self.env._('%s: the check out is before the check in.', option.name))

    def _em_on_sale(self):
        self.ensure_one()
        return self.active
