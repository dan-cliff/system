from odoo import api, fields, models


class ContractorWorker(models.Model):
    _inherit = 'contractor.worker'

    employee_id = fields.Many2one(
        'hr.employee', string='Learning Record', readonly=True, copy=False, index='btree_not_null',
        ondelete='set null',
        help='The employee record (type Contractor) Learning tracks this worker\'s training on. '
             'Made when the worker is first enrolled.')
    training_package_count = fields.Integer('Training Package Count', compute='_compute_training_counts')
    training_record_count = fields.Integer('Training Record Count', compute='_compute_training_counts')

    def _compute_training_counts(self):
        Assignment = self.env['lms.course.group.assignment']
        Record = self.env['lms.employee.record']
        can_read = Assignment.has_access('read') and Record.has_access('read')
        packages = records = {}
        if can_read:
            employees = self.employee_id
            packages = dict(Assignment._read_group(
                [('employee_id', 'in', employees.ids)], ['employee_id'], ['__count']))
            records = dict(Record._read_group(
                [('employee_id', 'in', employees.ids)], ['employee_id'], ['__count']))
        for worker in self:
            worker.training_package_count = packages.get(worker.employee_id, 0)
            worker.training_record_count = records.get(worker.employee_id, 0)

    @api.model_create_multi
    def create(self, vals_list):
        workers = super().create(vals_list)
        workers._sync_training_packages()
        return workers

    def write(self, vals):
        res = super().write(vals)
        if {'role_id', 'contractor_company_id', 'active'} & set(vals):
            self._sync_training_packages()
        if {'name', 'email', 'phone', 'active'} & set(vals):
            self._sync_employee()
        return res

    # ------------------------------------------------------------------
    # Learning employee record
    # ------------------------------------------------------------------
    def _employee_values(self):
        self.ensure_one()
        return {
            'name': self.name,
            'work_email': self.email,
            'work_phone': self.phone,
            'company_id': (self.company_id or self.contractor_company_id.company_id or self.env.company).id,
        }

    def _ensure_employee(self):
        """The worker's Learning employee record, made on first use."""
        Employee = self.env['hr.employee'].sudo()
        for worker in self.sudo().filtered(lambda w: not w.employee_id):
            worker.employee_id = Employee.create(dict(
                worker._employee_values(),
                employee_type='contractor',
                contractor_worker_id=worker.id,
                user_id=worker.login_user_id.id,
            ))
        return self.employee_id

    def _sync_employee(self):
        for worker in self.sudo().filtered('employee_id'):
            values = worker._employee_values()
            values['active'] = worker.active
            worker.employee_id.write(values)

    def _sync_portal_user(self):
        # Learning's portal finds the training of the logged-in user's
        # employee: link the worker's portal login to it.
        res = super()._sync_portal_user()
        for worker in self.sudo().filtered(lambda w: w.employee_id and w.login_user_id):
            if worker.employee_id.user_id != worker.login_user_id:
                worker.employee_id.user_id = worker.login_user_id
        return res

    # ------------------------------------------------------------------
    # Training packages
    # ------------------------------------------------------------------
    def _applicable_training_packages(self):
        self.ensure_one()
        return self.env['lms.course.group'].sudo().search([
            '|', '|',
            ('contractor_all_workers', '=', True),
            ('contractor_service_ids', 'in', self.contractor_company_id.service_ids.ids),
            ('contractor_role_ids', 'in', self.role_id.ids),
        ])

    def _sync_training_packages(self):
        """Enrol workers in the packages their company's services, their role
        (or all workers) call for; withdraw automatic enrolments that no
        longer apply and are not completed."""
        Assignment = self.env['lms.course.group.assignment'].sudo()
        for worker in self.sudo().with_context(active_test=False):
            packages = worker._applicable_training_packages() if worker.active else self.env['lms.course.group']
            current = Assignment.search([('employee_id', '=', worker.employee_id.id)]) if worker.employee_id else Assignment
            missing = packages - current.course_group_id
            if missing:
                employee = worker._ensure_employee()
                Assignment.create([{
                    'employee_id': employee.id,
                    'course_group_id': package.id,
                    'contractor_auto': True,
                } for package in missing])
            withdrawn = current.filtered(
                lambda a: a.contractor_auto and a.course_group_id not in packages and a.state != 'completed')
            withdrawn.record_ids.filtered(lambda r: r.state == 'not_started').unlink()
            withdrawn.unlink()

    # ------------------------------------------------------------------
    # Buttons
    # ------------------------------------------------------------------
    def action_enrol_training_package(self):
        self.ensure_one()
        employee = self._ensure_employee()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Enrol in Training Package'),
            'res_model': 'lms.course.group.assignment',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_employee_id': employee.id},
        }

    def action_assign_training(self):
        self.ensure_one()
        employee = self._ensure_employee()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Assign Training'),
            'res_model': 'lms.employee.record',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_employee_id': employee.id},
        }

    def action_view_training_packages(self):
        self.ensure_one()
        employee = self._ensure_employee()
        action = self.env['ir.actions.act_window']._for_xml_id('learning_management.action_lms_assignment')
        action.update(domain=[('employee_id', '=', employee.id)], context={'default_employee_id': employee.id})
        return action

    def action_view_training_records(self):
        self.ensure_one()
        employee = self._ensure_employee()
        action = self.env['ir.actions.act_window']._for_xml_id('learning_management.action_lms_employee_record')
        action.update(domain=[('employee_id', '=', employee.id)], context={'default_employee_id': employee.id})
        return action
