from odoo import fields, models


class EmEventType(models.Model):
    """What kind of event it is. Decides which sections an event shows."""
    _name = 'em.event.type'
    _description = 'Event Type'
    _order = 'sequence, name, id'

    name = fields.Char('Event Type', required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    color = fields.Integer('Colour', help='The colour of its events on the calendar.')
    description = fields.Text('Description', translate=True)
    show_attendees = fields.Boolean(
        'Attendee Registration', default=True,
        help='People can register to attend, with free or paid tickets.')
    show_vendors = fields.Boolean(
        'Vendor Registration', help='Vendors and stall holders can register for a stall.')
    show_accommodation = fields.Boolean(
        'Accommodation', help='Attendees and vendors can add accommodation to their registration.')
    vendor_online_purchase = fields.Boolean(
        'Vendors Can Purchase Online', default=True,
        help='The starting value for new events of this type; each event can change it. On: vendors pay for '
             'their stall in the online shop. Off: their booking waits for our confirmation and is invoiced '
             'separately.')


class EmVenue(models.Model):
    """Where events are held."""
    _name = 'em.venue'
    _description = 'Event Venue'
    _order = 'sequence, name, id'

    name = fields.Char('Venue', required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    street = fields.Char('Street')
    street2 = fields.Char('Street 2')
    city = fields.Char('City')
    state_id = fields.Many2one('res.country.state', string='State', domain="[('country_id', '=?', country_id)]")
    zip = fields.Char('Postcode')
    country_id = fields.Many2one('res.country', string='Country', default=lambda self: self.env.company.country_id)
    map_url = fields.Char('Map Link', help='Shown on the event page, e.g. a Google Maps link.')
    note = fields.Text('Access and Parking', translate=True, help='Shown on the event page.')

    def _em_address(self):
        self.ensure_one()
        locality = ' '.join(part for part in (self.city, self.state_id.code, self.zip) if part)
        return ', '.join(part for part in (self.street, self.street2, locality) if part)


class EmVendorCategory(models.Model):
    """What a vendor sells, e.g. food or crafts."""
    _name = 'em.vendor.category'
    _description = 'Vendor Category'
    _order = 'sequence, name, id'

    name = fields.Char('Vendor Category', required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
