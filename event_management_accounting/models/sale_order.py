from odoo import models


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _prepare_invoice(self):
        # Invoices of online orders show on the registration and event too.
        values = super()._prepare_invoice()
        registrations = self._em_registrations()
        if len(registrations) == 1:
            values['em_registration_id'] = registrations.id
        if len(registrations.event_id) == 1:
            values['em_event_id'] = registrations.event_id.id
        return values
