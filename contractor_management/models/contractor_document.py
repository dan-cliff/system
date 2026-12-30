from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from .portal_guard import check_portal_values

REVIEW_GROUP = 'contractor_management.group_contractor_document_review'
OPEN_STATES = ('required', 'submitted', 'approved', 'rejected')
# What a Contractor Manager may set from the portal (state only to submit).
PORTAL_DOCUMENT_FIELDS = {
    'attachment_ids', 'reference', 'issue_date', 'expiry_date', 'notes', 'state', 'submitted_date',
    'rejection_reason',
}


class ContractorDocument(models.Model):
    """A document a contractor company must submit (an insurance certificate,
    a licence, a SWMS, ...). Assigned automatically from the company's
    services (see contractor.document.type) or by hand, then submitted,
    reviewed and renewed when it expires."""
    _name = 'contractor.document'
    _description = 'Contractor Document'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'contractor_company_id, document_type_id, id desc'
    # Organisation follows the contractor company (CLAUDE.md > Organisation).
    _org_parent_field = 'contractor_company_id'

    name = fields.Char(compute='_compute_name', store=True)
    contractor_company_id = fields.Many2one(
        'contractor.company', string='Contractor Company', required=True, index=True,
        ondelete='cascade', tracking=True)
    document_type_id = fields.Many2one(
        'contractor.document.type', string='Document Type', required=True, index=True,
        ondelete='restrict', tracking=True)
    type_description = fields.Html(related='document_type_id.description', string='What to Provide')
    requires_expiry = fields.Boolean(related='document_type_id.requires_expiry')
    reference_label = fields.Char(related='document_type_id.reference_label')
    assignment = fields.Selection([
        ('auto', 'Automatic'),
        ('manual', 'Manual'),
    ], string='Assigned', default='manual', required=True, readonly=True,
        help='Automatic: required by the company\'s services. Manual: added by hand.')
    state = fields.Selection([
        ('required', 'Required'),
        ('submitted', 'Submitted'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('expired', 'Expired'),
        ('replaced', 'Replaced'),
        ('cancelled', 'Cancelled'),
    ], string='Status', default='required', required=True, tracking=True, copy=False)
    attachment_ids = fields.Many2many(
        'ir.attachment', 'contractor_document_attachment_rel', 'document_id', 'attachment_id',
        string='Files', copy=False)
    reference = fields.Char('Reference', tracking=True, help='Policy, licence or certificate number.')
    issue_date = fields.Date('Issued On', tracking=True)
    expiry_date = fields.Date(
        'Expires On', tracking=True, compute='_compute_expiry_date', store=True, readonly=False)
    expiry_status = fields.Selection([
        ('valid', 'Valid'),
        ('expiring', 'Expiring Soon'),
        ('expired', 'Expired'),
    ], string='Expiry', compute='_compute_expiry_status')
    submitted_date = fields.Datetime('Submitted At', readonly=True, copy=False)
    reviewed_by_id = fields.Many2one('res.users', string='Reviewed By', readonly=True, copy=False)
    reviewed_date = fields.Datetime('Reviewed At', readonly=True, copy=False)
    rejection_reason = fields.Text('Rejection Reason', tracking=True, copy=False)
    notes = fields.Text('Notes')
    user_id = fields.Many2one(
        'res.users', string='Responsible', related='contractor_company_id.user_id', store=True,
        readonly=True, help='The Responsible of the contractor company.')
    company_id = fields.Many2one(
        'res.company', string='Company', default=lambda self: self.env.company, index=True,
        compute='_compute_company_id', store=True, readonly=False)
    renewal_of_id = fields.Many2one(
        'contractor.document', string='Renewal Of', readonly=True, copy=False, ondelete='set null')

    @api.depends('document_type_id.name', 'contractor_company_id.name')
    def _compute_name(self):
        for doc in self:
            doc.name = ' – '.join(filter(None, [doc.document_type_id.name, doc.contractor_company_id.name]))

    @api.depends('contractor_company_id')
    def _compute_company_id(self):
        for doc in self:
            if doc.contractor_company_id.company_id:
                doc.company_id = doc.contractor_company_id.company_id

    @api.depends('issue_date', 'document_type_id')
    def _compute_expiry_date(self):
        for doc in self:
            months = doc.document_type_id.validity_months
            if doc.issue_date and months and doc.document_type_id.requires_expiry:
                doc.expiry_date = doc.issue_date + relativedelta(months=months)

    def _expiry_warning_days(self):
        return int(self.env['ir.config_parameter'].sudo().get_param(
            'contractor_management.expiry_warning_days', 30) or 30)

    @api.depends('expiry_date')
    def _compute_expiry_status(self):
        today = fields.Date.context_today(self)
        soon = today + relativedelta(days=self._expiry_warning_days())
        for doc in self:
            if not doc.expiry_date:
                doc.expiry_status = False
            elif doc.expiry_date < today:
                doc.expiry_status = 'expired'
            elif doc.expiry_date <= soon:
                doc.expiry_status = 'expiring'
            else:
                doc.expiry_status = 'valid'

    @api.model_create_multi
    def create(self, vals_list):
        if self.env.user.share and not self.env.su:
            # Contractor Managers add documents of their company by hand.
            for vals in vals_list:
                check_portal_values(self.env, self._name, vals,
                                    PORTAL_DOCUMENT_FIELDS | {'contractor_company_id', 'document_type_id'})
                vals['assignment'] = 'manual'
                vals.pop('state', None)
        return super().create(vals_list)

    def write(self, vals):
        check_portal_values(self.env, self._name, vals, PORTAL_DOCUMENT_FIELDS)
        if self.env.user.share and not self.env.su:
            if vals.get('state', 'submitted') != 'submitted' or self.filtered(
                    lambda d: d.state not in ('required', 'submitted', 'rejected')):
                raise AccessError(self.env._('From the portal, only documents still to submit can be changed.'))
        return super().write(vals)

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    def _check_can_review(self):
        if not self.env.user.has_group(REVIEW_GROUP):
            raise UserError(self.env._('You are not allowed to review contractor documents.'))

    def action_submit(self):
        for doc in self:
            if not doc.attachment_ids:
                raise UserError(self.env._('Attach the file for "%s" before submitting it.', doc.name))
            if doc.requires_expiry and not doc.expiry_date:
                raise UserError(self.env._('Enter the expiry date of "%s" before submitting it.', doc.name))
        self.write({'state': 'submitted', 'submitted_date': fields.Datetime.now(), 'rejection_reason': False})

    def action_approve(self):
        self._check_can_review()
        today = fields.Date.context_today(self)
        for doc in self:
            if doc.expiry_date and doc.expiry_date < today:
                raise UserError(self.env._('"%s" has already expired and cannot be approved.', doc.name))
        self.sudo().write({
            'state': 'approved', 'reviewed_by_id': self.env.uid, 'reviewed_date': fields.Datetime.now()})
        # An approved document replaces the company's older ones of the same type.
        for doc in self.sudo():
            older = doc.contractor_company_id.document_ids.filtered(
                lambda d: d.id < doc.id and d.document_type_id == doc.document_type_id
                and d.state in OPEN_STATES)
            older.write({'state': 'replaced'})

    def action_reject(self):
        self._check_can_review()
        for doc in self:
            if not doc.rejection_reason:
                raise UserError(self.env._('Enter the rejection reason for "%s" first.', doc.name))
        self.sudo().write({
            'state': 'rejected', 'reviewed_by_id': self.env.uid, 'reviewed_date': fields.Datetime.now()})

    def action_reset_required(self):
        self.write({'state': 'required'})

    def action_cancel(self):
        self.write({'state': 'cancelled'})

    def action_renew(self):
        """Start a new document of the same type (e.g. a renewed policy
        before the current one expires)."""
        self.ensure_one()
        renewal = self.copy({'renewal_of_id': self.id, 'issue_date': False, 'expiry_date': False,
                             'reference': False, 'notes': False})
        return {
            'type': 'ir.actions.act_window', 'res_model': 'contractor.document', 'res_id': renewal.id,
            'view_mode': 'form', 'target': 'current',
        }

    @api.model
    def _cron_check_expiry(self):
        """Daily: expire approved documents past their expiry date and ask
        for a renewal; remind the Responsible of documents expiring soon."""
        today = fields.Date.context_today(self)
        expired = self.sudo().search([('state', '=', 'approved'), ('expiry_date', '<', today)])
        for doc in expired:
            doc.state = 'expired'
            has_open = doc.contractor_company_id.document_ids.filtered(
                lambda d: d.document_type_id == doc.document_type_id and d.state in OPEN_STATES)
            if not has_open and doc.document_type_id.active:
                doc.copy({'renewal_of_id': doc.id, 'assignment': doc.assignment, 'issue_date': False,
                          'expiry_date': False, 'reference': False, 'notes': False})
        soon = today + relativedelta(days=self._expiry_warning_days())
        expiring = self.sudo().search([
            ('state', '=', 'approved'), ('expiry_date', '>=', today), ('expiry_date', '<=', soon)])
        activity_type = self.env.ref('mail.mail_activity_data_todo', raise_if_not_found=False)
        for doc in expiring:
            renewing = doc.contractor_company_id.document_ids.filtered(
                lambda d: d.document_type_id == doc.document_type_id and d.state in ('required', 'submitted'))
            if renewing or doc.activity_ids or not doc.user_id or not activity_type:
                continue
            doc.activity_schedule(
                activity_type_id=activity_type.id, user_id=doc.user_id.id, date_deadline=doc.expiry_date,
                summary=self.env._('Renew %s', doc.document_type_id.name))
