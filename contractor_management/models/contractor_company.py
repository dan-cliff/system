from odoo import api, fields, models
from odoo.exceptions import UserError

from .portal_guard import check_portal_values

APPROVE_GROUP = 'contractor_management.group_contractor_company_approve'
# What a Contractor Manager may change from the portal.
PORTAL_COMPANY_FIELDS = {
    'name', 'vat', 'street', 'street2', 'city', 'state_id', 'zip', 'country_id', 'email', 'phone', 'website',
}


class ContractorCompany(models.Model):
    """A contractor company: a business that does work for us. Its details
    (name, ABN, address, email, phone) live on a company partner, so bills,
    purchase orders and emails keep working with it."""
    _name = 'contractor.company'
    _description = 'Contractor Company'
    _inherit = ['contractor.partner.delegation', 'mail.thread', 'mail.activity.mixin']
    _inherits = {'res.partner': 'partner_id'}
    _order = 'name, id'
    _rec_names_search = ['name', 'email', 'ref', 'vat']

    partner_id = fields.Many2one(
        'res.partner', string='Partner', required=True, ondelete='cascade', index=True,
        bypass_search_access=True)
    state = fields.Selection([
        ('draft', 'New'),
        ('onboarding', 'Onboarding'),
        ('approved', 'Approved'),
        ('suspended', 'Suspended'),
    ], string='Status', default='draft', required=True, tracking=True, copy=False)
    service_ids = fields.Many2many(
        'contractor.service', 'contractor_company_service_rel', 'company_id', 'service_id',
        string='Services', tracking=True,
        help='What the company does for us. Decides the documents it must submit.')
    user_id = fields.Many2one(
        'res.users', string='Responsible', tracking=True, default=lambda self: self.env.user,
        help='The person on our side who looks after this contractor.')
    worker_ids = fields.One2many('contractor.worker', 'contractor_company_id', string='Workers')
    worker_count = fields.Integer('Worker Count', compute='_compute_worker_count')
    document_ids = fields.One2many('contractor.document', 'contractor_company_id', string='Documents')
    document_count = fields.Integer('Document Count', compute='_compute_document_stats')
    document_todo_count = fields.Integer(
        'Documents to Do', compute='_compute_document_stats',
        help='Documents still to be submitted, reviewed or replaced.')
    is_compliant = fields.Boolean(
        'Compliant', compute='_compute_is_compliant', store=True,
        help='Every document the company must hold is approved and in date.')
    next_expiry_date = fields.Date(
        'Next Document Expiry', compute='_compute_is_compliant', store=True,
        help='The earliest expiry date of its approved documents.')
    approved_date = fields.Date('Approved On', readonly=True, copy=False, tracking=True)
    approved_by_id = fields.Many2one('res.users', string='Approved By', readonly=True, copy=False)

    _partner_uniq = models.Constraint('UNIQUE (partner_id)', 'This partner is already a contractor company.')

    @api.model
    def default_get(self, fields_list):
        defaults = super().default_get(fields_list)
        if 'company_id' in fields_list and not defaults.get('company_id'):
            defaults['company_id'] = self.env.company.id
        return defaults

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('partner_id'):
                vals.setdefault('is_company', True)
        companies = super().create(vals_list)
        companies._sync_required_documents()
        return companies

    def write(self, vals):
        check_portal_values(self.env, self._name, vals, PORTAL_COMPANY_FIELDS)
        res = super().write(vals)
        if 'service_ids' in vals or 'company_id' in vals:
            self._sync_required_documents()
        return res

    def _compute_worker_count(self):
        counts = dict(self.env['contractor.worker']._read_group(
            [('contractor_company_id', 'in', self.ids)], ['contractor_company_id'], ['__count']))
        for company in self:
            company.worker_count = counts.get(company, 0)

    def _compute_document_stats(self):
        Document = self.env['contractor.document']
        totals = dict(Document._read_group(
            [('contractor_company_id', 'in', self.ids), ('state', '!=', 'cancelled')],
            ['contractor_company_id'], ['__count']))
        todo = dict(Document._read_group(
            [('contractor_company_id', 'in', self.ids), ('state', 'in', ('required', 'submitted', 'rejected'))],
            ['contractor_company_id'], ['__count']))
        for company in self:
            company.document_count = totals.get(company, 0)
            company.document_todo_count = todo.get(company, 0)

    @api.depends('document_ids.state', 'document_ids.expiry_date', 'document_ids.document_type_id')
    def _compute_is_compliant(self):
        today = fields.Date.context_today(self)
        for company in self:
            current = company.document_ids.filtered(lambda d: d.state not in ('cancelled', 'expired', 'replaced'))
            valid = current.filtered(
                lambda d: d.state == 'approved' and (not d.expiry_date or d.expiry_date >= today))
            company.is_compliant = all(
                doc_type in valid.document_type_id for doc_type in current.document_type_id)
            dates = [d for d in valid.mapped('expiry_date') if d]
            company.next_expiry_date = min(dates) if dates else False

    # ------------------------------------------------------------------
    # Required documents
    # ------------------------------------------------------------------
    def _sync_required_documents(self):
        """Assign every document type that applies to the company and that it
        has no open document for; withdraw automatic ones that no longer
        apply and have not been submitted yet."""
        Document = self.env['contractor.document'].sudo()
        types = self.env['contractor.document.type'].sudo().search([])
        for company in self.sudo():
            applicable = types.filtered(lambda t: t._applies_to(company))
            open_docs = company.document_ids.filtered(lambda d: d.state not in ('cancelled', 'expired', 'replaced'))
            missing = applicable - open_docs.document_type_id
            if missing:
                Document.create([{
                    'contractor_company_id': company.id,
                    'document_type_id': doc_type.id,
                    'assignment': 'auto',
                } for doc_type in missing])
            withdrawn = open_docs.filtered(
                lambda d: d.assignment == 'auto' and d.state == 'required'
                and d.document_type_id not in applicable)
            withdrawn.write({'state': 'cancelled'})

    # ------------------------------------------------------------------
    # Status
    # ------------------------------------------------------------------
    def _check_can_approve(self):
        if not self.env.user.has_group(APPROVE_GROUP):
            raise UserError(self.env._('You are not allowed to approve or suspend contractor companies.'))

    def action_start_onboarding(self):
        # Anyone who may edit the company may start its onboarding.
        self.check_access('write')
        self.sudo().write({'state': 'onboarding'})

    def action_approve(self):
        self._check_can_approve()
        not_ready = self.filtered(lambda c: not c.is_compliant)
        if not_ready:
            raise UserError(self.env._(
                "%(companies)s can't be approved yet: every required document must be approved and in date "
                "first. Check the Documents tab.",
                companies=', '.join(not_ready.mapped('name'))))
        self.sudo().write({
            'state': 'approved',
            'approved_date': fields.Date.context_today(self),
            'approved_by_id': self.env.uid,
        })

    def action_suspend(self):
        self._check_can_approve()
        self.sudo().write({'state': 'suspended'})

    def action_reset_draft(self):
        self._check_can_approve()
        self.sudo().write({'state': 'draft'})

    # ------------------------------------------------------------------
    # Smart buttons
    # ------------------------------------------------------------------
    def action_view_workers(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('contractor_management.action_contractor_worker')
        action.update(domain=[('contractor_company_id', '=', self.id)],
                      context={'default_contractor_company_id': self.id})
        return action

    def action_view_documents(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('contractor_management.action_contractor_document')
        action.update(domain=[('contractor_company_id', '=', self.id)],
                      context={'default_contractor_company_id': self.id, 'search_default_current': 1})
        return action

    def action_add_document(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Add Document'),
            'res_model': 'contractor.document',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_contractor_company_id': self.id, 'default_assignment': 'manual'},
        }

    @api.model
    @api.readonly
    def web_name_search(self, name, specification, domain=None, operator='ilike', limit=100):
        # Other apps' Contractor Company fields (contractor.company.link.mixin)
        # let their users pick a company by name, without access to the
        # Contractor Management app itself: names only.
        if self.env.context.get('contractor_company_pick') and not self.env.su:
            return super(ContractorCompany, self.sudo()).web_name_search(
                name, {'display_name': {}}, domain, operator, limit)
        return super().web_name_search(name, specification, domain, operator, limit)

    # Helpers for the integration modules (contractor_management_<app>):
    # each adds a count field and a smart button to the form.
    def _contractor_link_count(self, model, field_name, domain=None):
        if not self.env[model].has_access('read'):
            # The user doesn't use that app: nothing to count.
            for company in self:
                company[field_name] = 0
            return
        counts = dict(self.env[model]._read_group(
            [('contractor_company_id', 'in', self.ids)] + (domain or []),
            ['contractor_company_id'], ['__count']))
        for company in self:
            company[field_name] = counts.get(company, 0)

    def _contractor_link_action(self, model, name, xml_id=None, context=None):
        self.ensure_one()
        if xml_id:
            action = self.env['ir.actions.act_window']._for_xml_id(xml_id)
            action.pop('id', None)
        else:
            action = {'type': 'ir.actions.act_window', 'res_model': model, 'view_mode': 'list,form'}
        action.update({
            'name': name,
            'res_model': model,
            'domain': [('contractor_company_id', '=', self.id)],
            'context': dict(context or {}, default_contractor_company_id=self.id),
        })
        return action
