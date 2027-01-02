from odoo import api, fields, models
from odoo.exceptions import UserError

from odoo.addons.social_manager.providers import PROVIDER_CODES

PARAM_VIDEO_PRODUCTION = 'social_manager.video_production'
# Social Manager integrations whose Pages / Channels are shared with Video Production.
SYNCED_INTEGRATIONS = ('youtube',)


def video_sync_enabled(env):
    """Settings > Social Manager > Integrations > Video Production is on."""
    return env['ir.config_parameter'].sudo().get_param(PARAM_VIDEO_PRODUCTION) == 'True'


class VideoPlatform(models.Model):
    _inherit = 'video.platform'

    social_integration = fields.Char(string='Social Manager Integration', readonly=True, copy=False, index=True)
    is_social_synced = fields.Boolean(string='Synced with Social Manager', compute='_compute_is_social_synced')

    @api.depends('social_integration')
    def _compute_is_social_synced(self):
        enabled = video_sync_enabled(self.env)
        codes = self._social_platforms().mapped('code') if enabled else []
        for platform in self:
            platform.is_social_synced = bool(platform.social_integration) and platform.social_integration in codes

    @api.model
    def _social_platforms(self):
        return self.env['social.platform'].sudo().with_context(active_test=False).search(
            [('code', 'in', SYNCED_INTEGRATIONS)])

    @api.ondelete(at_uninstall=False)
    def _unlink_except_social_synced(self):
        for platform in self:
            if platform.is_social_synced:
                raise UserError('The Platform "%s" is synced from Social Manager and can\'t be deleted here.'
                                % platform.name)

    @api.model
    def _social_synced_platform(self, code):
        """Video Production's Platform for a Social Manager integration, created or adopted by name."""
        name = dict(PROVIDER_CODES)[code]
        Platform = self.sudo()
        platform = Platform.search([('social_integration', '=', code)], limit=1)
        if not platform:
            platform = Platform.search([('name', '=ilike', name), ('social_integration', '=', False)], limit=1)
        if platform:
            if platform.name != name or platform.social_integration != code:
                platform.write({'name': name, 'social_integration': code})
            return platform
        return Platform.create({'name': name, 'social_integration': code})

    @api.model
    def _social_sync_all(self):
        """Everything, when the integration is switched on."""
        platforms = self._social_platforms()
        for code in set(platforms.mapped('code')):
            self._social_synced_platform(code)
        platforms.channel_ids._sync_to_video_production()
        self.env['social.post']._sync_all_video_ideas()


class VideoPlatformChannel(models.Model):
    _inherit = 'video.platform.channel'

    social_channel_id = fields.Many2one('social.channel', string='Social Manager Page / Channel', readonly=True,
                                        copy=False, ondelete='set null', index='btree_not_null')
    is_social_synced = fields.Boolean(string='Synced with Social Manager', compute='_compute_is_social_synced')

    _social_channel_unique = models.Constraint(
        'UNIQUE(social_channel_id)', 'This Page / Channel is already synced to another Channel.')

    @api.depends('social_channel_id')
    def _compute_is_social_synced(self):
        enabled = video_sync_enabled(self.env)
        for channel in self:
            channel.is_social_synced = enabled and bool(channel.sudo().social_channel_id)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_social_synced(self):
        for channel in self:
            if channel.is_social_synced:
                raise UserError('The Channel "%s" is synced from Social Manager and can\'t be deleted here. '
                                'Remove it in Social Manager instead.' % channel.name)
