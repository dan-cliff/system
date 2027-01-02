from odoo import api, fields, models


class ContractorDocumentType(models.Model):
    """A document contractor companies must submit (e.g. Public Liability
    Insurance, Workers Compensation, SWMS). It is assigned automatically to
    every company that provides one of its services, or to every company when
    "All Contractor Companies" is ticked; it can also be assigned by hand."""
    _name = 'contractor.document.type'
    _description = 'Contractor Document Type'
    _order = 'sequence, name, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    description = fields.Html(help='What the contractor must provide (shown on the document).')
    all_companies = fields.Boolean(
        'All Contractor Companies',
        help='Required from every contractor company, whatever services it provides.')
    service_ids = fields.Many2many(
        'contractor.service', 'contractor_document_type_service_rel', 'document_type_id', 'service_id',
        string='Required for Services',
        help='Required from every company that provides one of these services.')
    requires_expiry = fields.Boolean(
        'Has an Expiry Date', default=True,
        help='The document expires (e.g. an insurance certificate) and must be renewed.')
    validity_months = fields.Integer(
        'Valid For (Months)',
        help='Suggests the expiry date from the issue date. Leave 0 to enter it by hand.')
    reference_label = fields.Char(
        'Reference Label', translate=True,
        help='What the reference is called on this document, e.g. "Policy Number" or "Licence Number".')
    company_ids = fields.Many2many(
        'res.company', string='Companies',
        help='Leave empty for every company.')

    _name_uniq = models.Constraint('UNIQUE (name)', 'A document type with this name already exists.')

    @api.model_create_multi
    def create(self, vals_list):
        types = super().create(vals_list)
        types._sync_companies()
        return types

    def write(self, vals):
        res = super().write(vals)
        if {'all_companies', 'service_ids', 'active', 'company_ids'} & set(vals):
            self._sync_companies()
        return res

    def _sync_companies(self):
        """Assign (or withdraw) these document types on every contractor
        company they now apply to (or no longer apply to)."""
        companies = self.env['contractor.company'].sudo().search([])
        companies._sync_required_documents()

    def _applies_to(self, company):
        """Whether this type is required from the contractor company."""
        self.ensure_one()
        if not self.active:
            return False
        if self.company_ids and company.company_id and company.company_id not in self.company_ids:
            return False
        return self.all_companies or bool(self.service_ids & company.service_ids)
