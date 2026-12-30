from odoo import api, fields, models
from odoo.exceptions import UserError

from .portal_guard import check_portal_values

PORTAL_WORKER_FIELDS = {
    'name', 'email', 'phone', 'function', 'role_id', 'start_date', 'emergency_contact_name',
    'emergency_contact_phone', 'image_1920', 'active',
}
PORTAL_WORKER = 'contractor_management.group_contractor_portal_worker'
PORTAL_MANAGER = 'contractor_management.group_contractor_portal_manager'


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

    login_user_id = fields.Many2one(
        'res.users', string='Portal User', readonly=True, copy=False, index='btree_not_null',
        ondelete='set null', help='The portal login of this worker (Grant Portal Access).')
    portal_access = fields.Boolean('Portal Access', compute='_compute_portal_access')
    is_contractor_manager = fields.Boolean(
        'Contractor Manager', tracking=True,
        help="On the portal, manages the company's details, workers and documents, and the workers' "
             "licences and qualifications. Other workers only see their own details and training.")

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
            check_portal_values(self.env, self._name, vals, PORTAL_WORKER_FIELDS | {'contractor_company_id'})
            if not vals.get('partner_id') and vals.get('contractor_company_id'):
                company = companies.browse(vals['contractor_company_id'])
                vals.setdefault('parent_id', company.partner_id.id)
                vals.setdefault('is_company', False)
                if company.company_id:
                    vals.setdefault('company_id', company.company_id.id)
        return super().create(vals_list)

    def write(self, vals):
        check_portal_values(self.env, self._name, vals, PORTAL_WORKER_FIELDS)
        res = super().write(vals)
        if 'contractor_company_id' in vals:
            for worker in self.sudo():
                worker.partner_id.parent_id = worker.contractor_company_id.partner_id
        if {'is_contractor_manager', 'active'} & set(vals):
            self.sudo()._sync_portal_user()
        return res

    # ------------------------------------------------------------------
    # Portal access
    # ------------------------------------------------------------------
    @api.depends('login_user_id.active')
    def _compute_portal_access(self):
        for worker in self:
            worker.portal_access = bool(worker.login_user_id.active)

    def _portal_group_ids(self):
        self.ensure_one()
        worker = self.env.ref(PORTAL_WORKER)
        manager = self.env.ref(PORTAL_MANAGER)
        if self.is_contractor_manager:
            return [(4, manager.id)]
        return [(4, worker.id), (3, manager.id)]

    def _sync_portal_user(self):
        for worker in self.filtered('login_user_id'):
            user = worker.login_user_id.with_context(active_test=False)
            user.write({'group_ids': worker._portal_group_ids(), 'active': worker.active and user.active})

    def action_grant_portal_access(self):
        """Give the worker a portal login on their own partner (no internal
        user), and email them the invitation to set their password."""
        self.check_access('write')
        for worker in self.sudo():
            if not worker.email:
                raise UserError(self.env._('Enter the email address of %s first: it is their login.', worker.name))
            user = worker.login_user_id or worker.partner_id.with_context(active_test=False).user_ids[:1]
            if user and not user.share:
                raise UserError(self.env._(
                    '%s is already an internal user and cannot also be a contractor portal user.', worker.name))
            if not user:
                company = worker.company_id or self.env.company
                user = self.env['res.users'].with_context(no_reset_password=True).create({
                    'login': worker.email,
                    'partner_id': worker.partner_id.id,
                    'company_id': company.id,
                    'company_ids': [(6, 0, company.ids)],
                    'group_ids': [(6, 0, [self.env.ref('base.group_portal').id])],
                })
            user.active = True
            worker.login_user_id = user
            worker._sync_portal_user()
            user.action_reset_password()
            worker.message_post(body=self.env._('Portal access granted; invitation sent to %s.', worker.email))
        return True

    def action_revoke_portal_access(self):
        self.check_access('write')
        for worker in self.sudo().filtered('login_user_id'):
            worker.login_user_id.write({
                'active': False,
                'group_ids': [(3, self.env.ref(PORTAL_MANAGER).id), (3, self.env.ref(PORTAL_WORKER).id)],
            })
            worker.message_post(body=self.env._('Portal access revoked.'))
        return True

    @api.onchange('contractor_company_id')
    def _onchange_contractor_company_id(self):
        if self.contractor_company_id.company_id:
            self.company_id = self.contractor_company_id.company_id
