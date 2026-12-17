from odoo import api, fields, models


class LmsCourseGroup(models.Model):
    _inherit = 'lms.course.group'

    contractor_all_workers = fields.Boolean(
        'All Contractor Workers', tracking=True,
        help='Enrol every contractor worker in this package automatically.')
    contractor_service_ids = fields.Many2many(
        'contractor.service', 'lms_course_group_contractor_service_rel', 'group_id', 'service_id',
        string='Contractor Services',
        help='Enrol the workers of contractor companies providing one of these services automatically.')
    contractor_role_ids = fields.Many2many(
        'contractor.worker.role', 'lms_course_group_contractor_role_rel', 'group_id', 'role_id',
        string='Contractor Roles / Trades',
        help='Enrol contractor workers with one of these roles automatically.')

    @api.model_create_multi
    def create(self, vals_list):
        packages = super().create(vals_list)
        if any(p.contractor_all_workers or p.contractor_service_ids or p.contractor_role_ids for p in packages):
            self.env['contractor.worker'].sudo().search([])._sync_training_packages()
        return packages

    def write(self, vals):
        res = super().write(vals)
        if {'contractor_all_workers', 'contractor_service_ids', 'contractor_role_ids', 'active'} & set(vals):
            self.env['contractor.worker'].sudo().search([])._sync_training_packages()
        return res


class LmsCourseGroupAssignment(models.Model):
    _name = 'lms.course.group.assignment'
    _inherit = ['lms.course.group.assignment', 'contractor.company.link.mixin']

    contractor_auto = fields.Boolean(
        'Enrolled Automatically', readonly=True, copy=False,
        help='Enrolled by the package\'s contractor rules (withdrawn again when they no longer apply).')

    @api.depends('employee_id.contractor_company_id')
    def _compute_contractor_company_id(self):
        for assignment in self:
            if assignment.employee_id.contractor_company_id:
                assignment.contractor_company_id = assignment.employee_id.contractor_company_id


class LmsEmployeeRecord(models.Model):
    _name = 'lms.employee.record'
    _inherit = ['lms.employee.record', 'contractor.company.link.mixin']

    @api.depends('employee_id.contractor_company_id')
    def _compute_contractor_company_id(self):
        for record in self:
            if record.employee_id.contractor_company_id:
                record.contractor_company_id = record.employee_id.contractor_company_id
