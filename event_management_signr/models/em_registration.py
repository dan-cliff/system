from odoo import models


class EmRegistration(models.Model):
    _inherit = 'em.registration'

    def action_signr_request_signature(self):
        # Vendors who are not confirmed yet have no contact to sign.
        self.check_access('read')
        self.sudo()._em_set_partner()
        return super().action_signr_request_signature()

    def action_em_request_signatures(self):
        """For the registrations picked in the list."""
        return {
            'type': 'ir.actions.act_window', 'name': self.env._('Request Signatures'),
            'res_model': 'em.signature.wizard', 'view_mode': 'form', 'target': 'new',
            'context': {'default_registration_ids': [(6, 0, self.ids)]},
        }
