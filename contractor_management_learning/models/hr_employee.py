from odoo import fields, models


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    contractor_worker_id = fields.Many2one(
        'contractor.worker', string='Contractor Worker', index='btree_not_null', ondelete='set null',
        copy=False, help='The contractor worker this employee record tracks training for.')
    contractor_company_id = fields.Many2one(
        'contractor.company', string='Contractor Company', related='contractor_worker_id.contractor_company_id',
        store=True, index='btree_not_null')
