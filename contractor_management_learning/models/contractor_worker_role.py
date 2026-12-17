from odoo import api, fields, models


class ContractorWorkerRole(models.Model):
    _inherit = 'contractor.worker.role'

    # The other side of the Training Package's "Contractor Roles / Trades":
    # editing either keeps both in step.
    training_package_ids = fields.Many2many(
        'lms.course.group', 'lms_course_group_contractor_role_rel', 'role_id', 'group_id',
        string='Training Packages',
        help='Workers with this role or trade are enrolled in these packages automatically, and '
             'withdrawn (unless completed) when a package is removed here.')

    @api.model_create_multi
    def create(self, vals_list):
        roles = super().create(vals_list)
        if roles.training_package_ids:
            roles._sync_worker_training()
        return roles

    def write(self, vals):
        res = super().write(vals)
        if 'training_package_ids' in vals or 'active' in vals:
            self._sync_worker_training()
        return res

    def _sync_worker_training(self):
        workers = self.env['contractor.worker'].sudo().search([('role_id', 'in', self.ids)])
        workers._sync_training_packages()
