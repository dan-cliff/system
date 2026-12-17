from lxml import etree

from odoo import api, fields, models


class ContractorCompanyLinkMixin(models.AbstractModel):
    """A Contractor Company on another app's records.

    The integration modules (``contractor_management_<app>``) add this mixin
    to the app's main models. The field is placed in the form's Organisation
    section (or a Contractor section when the form has none), added as an
    optional list column and as a search field with a "Contractor Company"
    group-by, so the integration modules need no view of their own for it.

    Set ``_contractor_partner_field`` to a partner field (e.g. the vendor of a
    bill or purchase order) to fill the Contractor Company in from it; picking
    a Contractor Company then fills an empty partner field in.
    """
    _name = 'contractor.company.link.mixin'
    _description = 'Contractor Company Link'
    _contractor_partner_field = False

    contractor_company_id = fields.Many2one(
        'contractor.company', string='Contractor Company', index='btree_not_null', ondelete='set null',
        compute='_compute_contractor_company_id', store=True, readonly=False, precompute=True)

    @api.depends(lambda self: [self._contractor_partner_field] if self._contractor_partner_field else [])
    def _compute_contractor_company_id(self):
        field = self._contractor_partner_field
        if not field:
            for record in self:
                record.contractor_company_id = record.contractor_company_id
            return
        partners = self[field].commercial_partner_id
        companies = self.env['contractor.company'].sudo().search([('partner_id', 'in', partners.ids)])
        by_partner = {company.partner_id.id: company.id for company in companies}
        for record in self:
            partner = record[field].commercial_partner_id
            if record.contractor_company_id and record.contractor_company_id.partner_id == partner:
                continue
            record.contractor_company_id = by_partner.get(partner.id, False)

    @api.onchange('contractor_company_id')
    def _onchange_contractor_company_link(self):
        field = self._contractor_partner_field
        if field and self.contractor_company_id and not self[field]:
            self[field] = self.contractor_company_id.partner_id

    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == 'form':
            self._contractor_add_form_field(arch)
        elif view_type == 'list':
            self._contractor_add_list_field(arch)
        elif view_type == 'search':
            self._contractor_add_search_field(arch)
        return arch, view

    @api.model
    def _contractor_has_field(self, arch):
        return bool(arch.xpath(
            "//field[@name='contractor_company_id'][not(ancestor::field)]"))

    @api.model
    def _contractor_add_form_field(self, arch):
        if self._contractor_has_field(arch):
            return
        field = etree.Element('field', {
            'name': 'contractor_company_id',
            'options': "{'no_create': True}",
            'context': "{'contractor_company_pick': True}",
        })
        # The Organisation section (org_structure), automatic or placed by the form.
        section = next(iter(arch.xpath("//group[@name='org_structure']")), None)
        if section is None:
            division = next(iter(arch.xpath(
                "//field[@name='org_division_id'][not(ancestor::field)]")), None)
            section = division.getparent() if division is not None else None
        if section is not None:
            section.append(field)
            # The section hides itself when no level has units; it now also
            # holds the Contractor Company, so it always shows.
            if 'org_show' in (section.get('invisible') or ''):
                del section.attrib['invisible']
            return
        group = etree.Element('group', {'name': 'contractor_company', 'string': self.env._('Contractor')})
        group.append(field)
        container = next(iter(arch.xpath('./sheet')), arch)
        notebook = next(iter(container.xpath('./notebook')), None)
        if notebook is not None:
            notebook.addprevious(group)
        else:
            container.append(group)

    @api.model
    def _contractor_add_list_field(self, arch):
        if arch.tag != 'list' or self._contractor_has_field(arch):
            return
        arch.append(etree.Element('field', {'name': 'contractor_company_id', 'optional': 'hide'}))

    @api.model
    def _contractor_add_search_field(self, arch):
        if arch.tag != 'search' or self._contractor_has_field(arch):
            return
        arch.append(etree.Element('field', {'name': 'contractor_company_id'}))
        group_by = etree.Element('filter', {
            'name': 'groupby_contractor_company',
            'string': self.env._('Contractor Company'),
            'context': "{'group_by': 'contractor_company_id'}",
        })
        existing = next(iter(arch.xpath("./group")), None)
        if existing is not None:
            existing.append(group_by)
        else:
            arch.append(group_by)
