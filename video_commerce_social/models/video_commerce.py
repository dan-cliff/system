from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

# What YouTube replaces when a video's snippet is updated: anything left out is lost.
SNIPPET_FIELDS = ('title', 'categoryId', 'tags', 'defaultLanguage', 'defaultAudioLanguage')


class VideoCommerce(models.Model):
    _inherit = 'video.commerce'

    social_income_ids = fields.One2many('social.income', 'video_commerce_id', string='YouTube Income Entries')
    ad_revenue = fields.Monetary(
        string='YouTube Income', compute='_compute_ad_revenue', store=True,
        help='Income of this video in Social Manager.')
    social_channel_id = fields.Many2one(
        'social.channel', string='YouTube Channel', check_company=True, copy=False,
        domain="[('platform_id.code', '=', 'youtube')]", groups='social_manager.group_social_user',
        help='The connected channel this video is on.')
    youtube_updated_at = fields.Datetime(string='Updated on YouTube', readonly=True, copy=False)

    @api.depends('social_income_ids.amount', 'youtube_video_id')
    def _compute_ad_revenue(self):
        self.mapped('youtube_video_id')  # finds the income of a new video ID first
        for video in self:
            video.ad_revenue = sum(video.social_income_ids.mapped('amount'))

    @api.depends('ad_revenue')
    def _compute_net_result(self):
        super()._compute_net_result()
        for video in self:
            video.net_result += video.ad_revenue

    def _link_youtube_income(self):
        """Find the income of videos added, or put online, after it was imported."""
        Income = self.env['social.income'].sudo()
        incomes = Income.search([('video_commerce_id', 'in', self.ids)])
        for youtube_id in filter(None, self.mapped('youtube_video_id')):
            incomes |= Income.search([
                '|', ('external_ref', '=like', f'yt-{youtube_id}-%'),
                ('publication_id.external_id', '=', youtube_id)])
        self.env.add_to_compute(Income._fields['video_commerce_id'], incomes)

    def _compute_youtube_video_id(self):
        super()._compute_youtube_video_id()
        self.filtered('id')._link_youtube_income()

    def write(self, vals):
        result = super().write(vals)
        if {'active', 'company_id'} & set(vals):
            self._link_youtube_income()
        return result

    def action_update_youtube(self):
        """Put the links in the description of the video on YouTube."""
        self.ensure_one()
        if not self.env.su and not self.env.user.has_group('video_commerce_social.group_video_commerce_youtube'):
            raise AccessError(_('You are not allowed to update videos on YouTube.'))
        self.check_access('read')
        video = self.sudo()
        channel = video.social_channel_id
        if not video.youtube_video_id:
            raise UserError(_('Add the YouTube URL of this video first.'))
        if not channel:
            raise UserError(_('Choose the YouTube channel this video is on first.'))
        provider = channel._get_provider()
        token = channel._get_access_token()
        items = provider._request(
            'GET', 'videos', token=token, params={'part': 'snippet', 'id': video.youtube_video_id}).get('items')
        if not items:
            raise UserError(_('YouTube does not know this video. Check its URL.'))
        current = items[0]['snippet']
        if current.get('channelId') != channel.external_id:
            raise UserError(_('This video is not on the channel %s.', channel.name))
        description = video._merge_description(current.get('description'))
        if description != current.get('description'):
            snippet = {key: current[key] for key in SNIPPET_FIELDS if key in current}
            snippet['description'] = description
            provider._request('PUT', 'videos', token=token, params={'part': 'snippet'},
                              json={'id': video.youtube_video_id, 'snippet': snippet})
        video.youtube_updated_at = fields.Datetime.now()
        video.message_post(
            body=_('Links updated in the description on YouTube.'), author_id=self.env.user.partner_id.id)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': _('The links are in the description on YouTube.'),
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }
