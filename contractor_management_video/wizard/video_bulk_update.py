from odoo import api, fields, models


class VideoProductionBulkUpdate(models.TransientModel):
    _inherit = 'video.production.bulk.update'

    update_contractor_company_id = fields.Boolean('Change Contractor Company')
    contractor_company_id = fields.Many2one('contractor.company', 'Contractor Company')

    @api.model
    def _bulk_layout(self):
        layout = super()._bulk_layout()
        layout[0][1].append('contractor_company_id')
        return layout
