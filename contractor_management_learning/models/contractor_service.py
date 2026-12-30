from odoo import api, fields, models


class ContractorService(models.Model):
    _inherit = 'contractor.service'

    # The other side of the Training Package's "Contractor Services":
    # editing either keeps both in step.
    training_package_ids = fields.Many2many(
        'lms.course.group', 'lms_course_group_contractor_service_rel', 'service_id', 'group_id',
        string='Training Packages',
        help='Workers of contractor companies providing this service are enrolled in these packages '
             'automatically, and withdrawn (unless completed) when a package is removed here.')

    @api.model_create_multi
    def create(self, vals_list):
        services = super().create(vals_list)
        if services.training_package_ids:
            services._sync_worker_training()
        return services

    def write(self, vals):
        res = super().write(vals)
        if 'training_package_ids' in vals or 'active' in vals:
            self._sync_worker_training()
        return res

    def _sync_worker_training(self):
        workers = self.env['contractor.worker'].sudo().search(
            [('contractor_company_id.service_ids', 'in', self.ids)])
        workers._sync_training_packages()
