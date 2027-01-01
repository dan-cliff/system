import re

from odoo import api, fields, models

# The reference Social Manager gives YouTube income: yt-<video id>-<yyyy-mm-dd>.
YOUTUBE_REF_RE = re.compile(r'^yt-([A-Za-z0-9_-]{11})-\d{4}-\d{2}-\d{2}$')


class SocialIncome(models.Model):
    _inherit = 'social.income'

    video_commerce_id = fields.Many2one(
        'video.commerce', string='Shoppable Video', compute='_compute_video_commerce_id', store=True,
        index='btree_not_null', ondelete='set null')

    @api.depends('external_ref', 'publication_id.external_id', 'company_id', 'platform_id.code')
    def _compute_video_commerce_id(self):
        for income in self:
            youtube_id = False
            if income.platform_id.code == 'youtube':
                match = YOUTUBE_REF_RE.match(income.external_ref or '')
                youtube_id = match.group(1) if match else income.publication_id.external_id
            income.video_commerce_id = youtube_id and self.env['video.commerce'].sudo().search([
                ('youtube_video_id', '=', youtube_id), ('company_id', '=', income.company_id.id)], limit=1)
