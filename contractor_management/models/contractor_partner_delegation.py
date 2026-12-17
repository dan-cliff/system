from odoo import api, models


class ContractorPartnerDelegation(models.AbstractModel):
    """Contractor Companies and Workers keep their details on a res.partner
    (``_inherits``), so bills, purchase orders and emails see the same name,
    email, phone and address.

    The partner is written with sudo() after checking access on the company or
    worker itself, so the Contractor Management permissions decide who may
    edit, not the partner access rights of the Contacts app (as in Advanced
    Accounts' advanced.partner.delegation)."""
    _name = 'contractor.partner.delegation'
    _description = 'Contractor record kept on a partner'

    def _split_partner_vals(self, vals):
        own, partner = {}, {}
        for name, value in vals.items():
            field = self._fields.get(name)
            (partner if field and field.inherited else own)[name] = value
        return own, partner

    @api.model_create_multi
    def create(self, vals_list):
        Partner = self.env['res.partner'].sudo()
        own_list = []
        for vals in vals_list:
            own, partner_vals = self._split_partner_vals(vals)
            if own.get('partner_id'):
                if partner_vals:
                    Partner.browse(own['partner_id']).write(partner_vals)
            else:
                own['partner_id'] = Partner.create(partner_vals).id
            own_list.append(own)
        self.check_access('create')
        records = super(ContractorPartnerDelegation, self.sudo()).create(own_list).sudo(self.env.su)
        records.check_access('create')
        return records

    def write(self, vals):
        own, partner_vals = self._split_partner_vals(vals)
        result = super().write(own)
        if partner_vals:
            self.check_access('write')
            self.partner_id.sudo().write(partner_vals)
        return result
