from odoo import fields, models


class ContractorCompany(models.Model):
    _inherit = 'contractor.company'

    contractor_video_count = fields.Integer('Productions Count', compute='_compute_contractor_video_count')

    def _compute_contractor_video_count(self):
        self._contractor_link_count('video.production', 'contractor_video_count')

    def action_view_contractor_video(self):
        return self._contractor_link_action('video.production', self.env._('Productions'), 'video_production.action_video_production')
