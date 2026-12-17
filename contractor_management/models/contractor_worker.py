from odoo import api, fields, models


class ContractorWorker(models.Model):
    """A person working for a contractor company. Their details live on a
    partner under the company's partner."""
    _name = 'contractor.worker'
    _description = 'Contractor Worker'
    _inherit = ['contractor.partner.delegation', 'mail.thread', 'mail.activity.mixin']
    _inherits = {'res.partner': 'partner_id'}
    _order = 'name, id'
    _rec_names_search = ['name', 'email', 'contractor_company_id.name']

    partner_id = fields.Many2one(
        'res.partner', string='Partner', required=True, ondelete='cascade', index=True,
        bypass_search_access=True)
    contractor_company_id = fields.Many2one(
        'contractor.company', string='Contractor Company', required=True, index=True,
        ondelete='restrict', tracking=True)
    role_id = fields.Many2one('contractor.worker.role', string='Role / Trade', tracking=True)
    user_id = fields.Many2one(
        'res.users', string='Responsible', related='contractor_company_id.user_id', store=True,
        readonly=True, help="The Responsible of the worker's contractor company.")
    company_state = fields.Selection(related='contractor_company_id.state', string='Company Status')
    company_compliant = fields.Boolean(related='contractor_company_id.is_compliant', string='Company Compliant')
    start_date = fields.Date('Started With Us', tracking=True)
    emergency_contact_name = fields.Char('Emergency Contact')
    emergency_contact_phone = fields.Char('Emergency Phone')

    _partner_uniq = models.Constraint('UNIQUE (partner_id)', 'This partner is already a contractor worker.')

    @api.model
    def default_get(self, fields_list):
        defaults = super().default_get(fields_list)
        if 'company_id' in fields_list and not defaults.get('company_id'):
            defaults['company_id'] = self.env.company.id
        return defaults

    @api.model_create_multi
    def create(self, vals_list):
        companies = self.env['contractor.company'].sudo()
        for vals in vals_list:
            if not vals.get('partner_id') and vals.get('contractor_company_id'):
                company = companies.browse(vals['contractor_company_id'])
                vals.setdefault('parent_id', company.partner_id.id)
                vals.setdefault('is_company', False)
                if company.company_id:
                    vals.setdefault('company_id', company.company_id.id)
        return super().create(vals_list)

    def write(self, vals):
        res = super().write(vals)
        if 'contractor_company_id' in vals:
            for worker in self.sudo():
                worker.partner_id.parent_id = worker.contractor_company_id.partner_id
        return res

    @api.onchange('contractor_company_id')
    def _onchange_contractor_company_id(self):
        if self.contractor_company_id.company_id:
            self.company_id = self.contractor_company_id.company_id
