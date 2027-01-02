from odoo import api, fields, models


class AdvancedAction(models.Model):
    _inherit = ['advanced.action', 'contractor.company.link.mixin']

    source_app = fields.Selection(
        selection_add=[('contractor', 'Contractor Management')], ondelete={'contractor': 'set default'},
    )
    # Actions raised from a contractor company go when it is deleted.
    contractor_company_id = fields.Many2one(ondelete='cascade')

    # The Contractor Company is also a plain selector on any app's action (e.g.
    # an incident's corrective action done by a contractor), so it is not one
    # of _action_sources: picking it must not move the action out of its app.
    # Actions raised from the company's Actions button are Contractor
    # Management's (default_source_app in its context) and take the
    # company's Company and Organisation.
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('source_app') == 'contractor' and vals.get('contractor_company_id'):
                company = self.env['contractor.company'].sudo().browse(vals['contractor_company_id'])
                if company.company_id:
                    vals.setdefault('company_id', company.company_id.id)
        return super().create(vals_list)
