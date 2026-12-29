from odoo import api, models, tools
from odoo.fields import Domain
from odoo.tools import config


class IrRule(models.Model):
    _inherit = 'ir.rule'

    # With ``org_all_companies`` in the context, multi-company rules cover all
    # the user's own companies instead of those ticked in the company switcher.
    # The web client resets allowed_company_ids on every request, so the
    # Generate Org Chart wizard can't use that key.
    @api.model
    def _eval_context(self):
        context = super()._eval_context()
        if self.env.context.get('org_all_companies'):
            context['company_ids'] = self.env.user.company_ids.ids
        return context

    def _compute_domain_keys(self):
        return super()._compute_domain_keys() + ['org_all_companies']

    @api.model
    @tools.conditional(
        'xml' not in config['dev_mode'],
        tools.ormcache('self.env.uid', 'self.env.su', 'model_name', 'mode',
                       'tuple(self._compute_domain_context_values())'),
    )
    def _compute_domain(self, model_name: str, mode: str = "read") -> Domain:
        domain = super()._compute_domain(model_name, mode)
        if self.env.su or not getattr(self.env[model_name], '_org_scoped', False):
            return domain
        user = self.env.user.sudo()
        scope_domain = user._get_org_scope_domain(model_name)
        if scope_domain is None:
            return domain
        if model_name == 'res.partner':
            # res.users inherits res.partner, so a hidden contact hides its
            # user: always show the user's own contact, every user's contact
            # and the companies' contacts.
            company_partners = self.env['res.company'].sudo().search([]).partner_id
            scope_domain = (
                scope_domain
                | Domain('id', 'in', (user.partner_id | company_partners).ids)
                | Domain('user_ids', '!=', False)
            )
        return (domain & scope_domain).optimize(self.env[model_name])
