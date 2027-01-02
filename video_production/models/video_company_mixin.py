# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError
from odoo.fields import Domain
from odoo.tools import SQL
from odoo.tools.misc import unquote


class VideoCompanyMixin(models.AbstractModel):
    """Records that belong to one or more companies."""
    _name = 'video.company.mixin'
    _description = 'Video Production Companies'

    # Whether a record needs at least one company; otherwise a record without
    # any is shared with all of them.
    _video_company_required = False
    # Organisation Structure: offer its fields in the search view.
    _org_search = True

    company_ids = fields.Many2many(
        'res.company',
        string='Companies',
        default=lambda self: self.env.company,
        tracking=True,
        help='The companies this record is for. Leave empty to share it with every company.',
    )
    # Technical: the one company for currencies, dashboards and linked records.
    company_id = fields.Many2one(
        'res.company',
        string='Main Company',
        compute='_compute_company_id',
        store=True,
        index=True,
    )
    # Technical, for the record rules: rules are checked as superuser, so a rule on
    # company_ids would put companies the user can't see in the cache the user's own
    # reads share, and opening the record would fail.
    all_company_ids = fields.Many2many(
        'res.company',
        string='All Companies',
        compute='_compute_all_company_ids',
        compute_sudo=True,
        search='_search_all_company_ids',
    )

    @api.depends('company_ids')
    def _compute_company_id(self):
        for record in self:
            companies = record._all_companies()
            if not record.company_id or record.company_id not in companies:
                current = self.env.company
                record.company_id = current if current in companies else companies[:1]

    @api.depends('company_ids')
    def _compute_all_company_ids(self):
        for record in self:
            record.all_company_ids = record._all_companies()

    def _search_all_company_ids(self, operator, value):
        return [('company_ids', operator, value)]

    def _all_companies(self):
        """Every company of the record, as superuser, including those that aren't switched
        on (which the cached company_ids may leave out)."""
        self.ensure_one()
        if not isinstance(self.id, int):
            return self.sudo().company_ids
        field = self._fields['company_ids']
        rows = self.env.execute_query(SQL(
            'SELECT %s FROM %s WHERE %s = %s', SQL.identifier(field.column2),
            SQL.identifier(field.relation), SQL.identifier(field.column1), self.id))
        return self.env['res.company'].sudo().browse([row[0] for row in rows]).sorted()

    def _add_companies(self, companies):
        """Also give a new record the companies its source has that aren't switched on for the
        user, who can't choose those."""
        for record in self:
            record.company_id  # settled first, from the companies the user works in
            missing = companies - record._all_companies()
            if missing:
                record.sudo().with_context(tracking_disable=True).write({
                    'company_ids': [(4, company.id) for company in missing]})

    @api.constrains('company_ids')
    def _check_video_company(self):
        if self._video_company_required:
            for record in self:
                if not record._all_companies():
                    raise ValidationError(_('Choose at least one Company for "%s".', record.display_name))

    @api.model
    def _check_company_domain(self, companies):
        # Records of other models that must be of the same company: any of ours will do.
        if not companies:
            return Domain('all_company_ids', '=', False)
        if isinstance(companies, unquote):
            return Domain('all_company_ids', 'in', unquote(f'{companies} + [False]'))
        ids = [companies] if isinstance(companies, int) else [
            company if isinstance(company, int) else company.id for company in companies]
        return Domain('all_company_ids', 'in', ids + [False])


class VideoProductionChildMixin(models.AbstractModel):
    """Records of a production, which take its companies unless given their own."""
    _name = 'video.production.child.mixin'
    _description = 'Record of a Video Production'
    _inherit = ['video.company.mixin']

    @api.model
    def _video_production_companies(self, production_id):
        production = self.env['video.production'].sudo().browse(production_id).exists()
        return production._all_companies() if production else self.env['res.company']

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if 'company_ids' in fields_list and res.get('production_id') and 'default_company_ids' not in self.env.context:
            # Only those switched on: the user can't read the others.
            companies = self._video_production_companies(res['production_id']) & self.env.companies
            res['company_ids'] = [(6, 0, companies.ids)]
        return res

    @api.model_create_multi
    def create(self, vals_list):
        inherited = {}
        for index, vals in enumerate(vals_list):
            if 'company_ids' not in vals and vals.get('production_id'):
                companies = self._video_production_companies(vals['production_id'])
                vals['company_ids'] = [(6, 0, (companies & self.env.companies).ids)]
                inherited[index] = companies
        records = super().create(vals_list)
        for index, companies in inherited.items():
            records[index]._add_companies(companies)
        return records

    @api.onchange('production_id')
    def _onchange_production_companies(self):
        if self.production_id and not self._origin:
            self.company_ids = self._video_production_companies(self.production_id._origin.id) & self.env.companies
