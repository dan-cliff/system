from odoo import api, models

SYNCED = ('name', 'email', 'phone')


class AdvancedMarketingContact(models.Model):
    _name = 'advanced.marketing.contact'
    _inherit = ['advanced.marketing.contact', 'advanced.accounts.mixin']
    # marketing contacts have no partner: the fields are their own
    _adv_partner_field = False

    def _adv_contact_values(self, contact):
        """Details of an Advanced Accounts Contact, as a marketing contact keeps them."""
        contact = contact.sudo()
        return {'name': contact.name, 'email': contact.email, 'phone': contact.phone,
                'company_name': contact.account_id.name, 'country_id': contact.country_id.id}

    @api.onchange('adv_contact_id')
    def _onchange_adv_contact_details(self):
        if self.adv_contact_id:
            self.update(self._adv_contact_values(self.adv_contact_id))

    @api.model
    def _adv_from_contacts(self, contacts):
        """The marketing contacts of Advanced Accounts Contacts, made or linked by email."""
        result = self.browse()
        for contact in contacts:
            found = self.search([('adv_contact_id', '=', contact.id), ('company_id', '=', self.env.company.id)], limit=1)
            if not found:
                values = self._adv_contact_values(contact)
                found = self._find_or_create(values, self.env['advanced.marketing.list'])
                found.write({'adv_contact_id': contact.id, 'adv_account_id': contact.account_id.id})
            result |= found
        return result


class AdvancedContact(models.Model):
    _inherit = 'advanced.contact'

    def action_add_to_marketing_list(self):
        return self.env['advanced.marketing.contact']._adv_from_contacts(self).action_add_to_list()


class ResPartner(models.Model):
    _inherit = 'res.partner'

    def write(self, vals):
        res = super().write(vals)
        # a Contact's details live on its partner
        changed = [name for name in SYNCED if name in vals]
        if changed:
            linked = self.env['advanced.marketing.contact'].sudo().search(
                [('adv_contact_id.partner_id', 'in', self.ids)])
            for contact in linked:
                partner = contact.adv_contact_id.partner_id
                contact.write({name: partner[name] for name in changed if name != 'name' or partner.name})
        return res
