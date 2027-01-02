from odoo import api, models

from .video_platform import SYNCED_INTEGRATIONS, video_sync_enabled


class SocialPlatform(models.Model):
    _inherit = 'social.platform'

    @api.model_create_multi
    def create(self, vals_list):
        platforms = super().create(vals_list)
        platforms._sync_platform_to_video_production()
        return platforms

    def write(self, vals):
        result = super().write(vals)
        if 'code' in vals:
            self._sync_platform_to_video_production()
        return result

    def unlink(self):
        channels = self.with_context(active_test=False).sudo().channel_ids._video_channels()
        result = super().unlink()
        channels._remove_unused()
        return result

    def _sync_platform_to_video_production(self):
        if not video_sync_enabled(self.env):
            return
        for code in set(self.mapped('code')) & set(SYNCED_INTEGRATIONS):
            self.env['video.platform']._social_synced_platform(code)
        self.with_context(active_test=False).sudo().channel_ids._sync_to_video_production()


class SocialChannel(models.Model):
    _inherit = 'social.channel'

    @api.model_create_multi
    def create(self, vals_list):
        channels = super().create(vals_list)
        channels._sync_to_video_production()
        return channels

    def write(self, vals):
        result = super().write(vals)
        if {'name', 'external_id', 'platform_id'} & set(vals):
            self._sync_to_video_production()
        return result

    def unlink(self):
        channels = self._video_channels()
        result = super().unlink()
        channels._remove_unused()
        return result

    def _video_channels(self):
        """Video Production's Channels synced from these Pages / Channels."""
        return self.env['video.platform.channel'].sudo().search([('social_channel_id', 'in', self.ids)])

    def _sync_to_video_production(self):
        """Create or update Video Production's Channel for each of these Pages / Channels."""
        if not video_sync_enabled(self.env):
            return
        VideoChannel = self.env['video.platform.channel'].sudo()
        for channel in self.sudo():
            video_channel = channel._video_channels()
            if channel.platform_id.code not in SYNCED_INTEGRATIONS:
                video_channel.social_channel_id = False
                continue
            platform = self.env['video.platform']._social_synced_platform(channel.platform_id.code)
            if not video_channel:
                # Adopt a Channel that was added by hand before.
                manual = [('platform_id', '=', platform.id), ('social_channel_id', '=', False)]
                if channel.external_id:
                    video_channel = VideoChannel.search(
                        manual + [('reference_id', '=', channel.external_id)], limit=1)
                if not video_channel:
                    video_channel = VideoChannel.search(
                        manual + [('name', '=ilike', channel.name), ('reference_id', '=', False)], limit=1)
            vals = {'name': channel.name, 'platform_id': platform.id, 'social_channel_id': channel.id}
            if channel.external_id:
                vals['reference_id'] = channel.external_id
            if video_channel:
                video_channel.write(vals)
            else:
                VideoChannel.create(vals)


class VideoPlatformChannel(models.Model):
    _inherit = 'video.platform.channel'

    def _remove_unused(self):
        """Their Page / Channel was deleted in Social Manager: delete them too, except those Video
        Production uses, which become ordinary Channels."""
        for channel in self.sudo().exists():
            if not (channel.playlist_ids
                    or self.env['video.metadata'].sudo().search_count([('channel_id', '=', channel.id)], limit=1)
                    or self.env['video.idea'].sudo().with_context(active_test=False).search_count(
                        [('channel_ids', 'in', channel.id)], limit=1)):
                channel.unlink()
