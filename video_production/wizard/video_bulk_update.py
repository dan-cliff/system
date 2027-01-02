# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError

from odoo.addons.bulk_update.models.bulk_update_mixin import MANY2MANY_MODES, YES_NO


def _users(string):
    return fields.Many2one('res.users', string, domain=[('share', '=', False)])


class VideoBulkUpdateMixin(models.AbstractModel):
    """What the Bulk Update dialogs of this app share: the permission and the Companies."""
    _name = 'video.bulk.update.mixin'
    _description = 'Video Production Bulk Update'
    _inherit = ['bulk.update.mixin']
    _bulk_group = 'video_production.group_video_bulk_update'

    mode_company_ids = fields.Selection(MANY2MANY_MODES, 'Change Companies', default='none', required=True)
    company_ids = fields.Many2many('res.company', string='Companies')

    @api.model
    def _bulk_field_attributes(self, name):
        attributes = super()._bulk_field_attributes(name)
        if name == 'company_ids':
            attributes['groups'] = 'base.group_multi_company'
        return attributes

    def _bulk_write(self, records, vals):
        had_companies = records.filtered(lambda r: r._all_companies()) if self.mode_company_ids == 'remove' else ()
        super()._bulk_write(records, vals)
        for record in had_companies:
            if not record._all_companies():
                raise UserError(_(
                    '"%s" would be left without a company. Replace its Companies instead.', record.display_name))

    def _bulk_check_status(self, records, status, manager_statuses):
        """The statuses only a manager's buttons set, or change again, are also theirs here."""
        if self.env.user.has_group('video_production.group_video_production_manager'):
            return
        if status in manager_statuses or any(r.state in manager_statuses for r in records if r.state != status):
            labels = dict(records._fields['state']._description_selection(self.env))
            raise AccessError(_(
                'Only a Video Production Manager can change the Status to or from %s in bulk.',
                ', '.join(labels[s] for s in manager_statuses)))


class VideoIdeaBulkUpdate(models.TransientModel):
    _name = 'video.idea.bulk.update'
    _description = 'Bulk Update Content Ideas'
    _inherit = ['video.bulk.update.mixin']
    _bulk_model = 'video.idea'
    _bulk_required = ('stage_id', 'kanban_state', 'video_type')

    update_stage_id = fields.Boolean('Change Stage')
    stage_id = fields.Many2one('video.idea.stage', 'Stage')
    update_kanban_state = fields.Boolean('Change Status')
    kanban_state = fields.Selection(lambda self: self._bulk_selection('kanban_state'), 'Status')
    update_video_type = fields.Boolean('Change Content Type')
    video_type = fields.Selection(lambda self: self._bulk_selection('video_type'), 'Content Type')
    mode_tag_ids = fields.Selection(MANY2MANY_MODES, 'Change Tags', default='none', required=True)
    tag_ids = fields.Many2many('video.idea.tag', string='Tags')

    @api.model
    def _bulk_layout(self):
        return [
            (_('Pipeline'), ['stage_id', 'kanban_state']),
            (_('Content Details'), ['company_ids', 'video_type', 'tag_ids']),
        ]


class VideoProductionBulkUpdate(models.TransientModel):
    _name = 'video.production.bulk.update'
    _description = 'Bulk Update Productions'
    _inherit = ['video.bulk.update.mixin']
    _bulk_model = 'video.production'
    _bulk_required = ('stage_id', 'kanban_state', 'video_type')

    update_stage_id = fields.Boolean('Change Stage')
    stage_id = fields.Many2one('video.production.stage', 'Stage')
    update_kanban_state = fields.Boolean('Change Status')
    kanban_state = fields.Selection(lambda self: self._bulk_selection('kanban_state'), 'Status')
    update_video_type = fields.Boolean('Change Content Type')
    video_type = fields.Selection(lambda self: self._bulk_selection('video_type'), 'Content Type')
    update_partner_id = fields.Boolean('Change Client / Brand')
    partner_id = fields.Many2one('res.partner', 'Client / Brand')
    update_producer_id = fields.Boolean('Change Producer / Owner')
    producer_id = _users('Producer / Owner')
    update_editor_id = fields.Boolean('Change Lead Editor')
    editor_id = _users('Lead Editor')
    update_thumbnail_artist_id = fields.Boolean('Change Thumbnail Artist')
    thumbnail_artist_id = _users('Thumbnail Artist')
    update_date_planned_shoot = fields.Boolean('Change Planned Shoot Date')
    date_planned_shoot = fields.Date('Planned Shoot Date')
    update_date_planned_edit = fields.Boolean('Change Planned Edit Date')
    date_planned_edit = fields.Date('Planned Edit Date')
    update_date_planned_publish = fields.Boolean('Change Planned Publish Date')
    date_planned_publish = fields.Date('Planned Publish Date')
    update_date_published = fields.Boolean('Change Published Date')
    date_published = fields.Date('Published Date')
    mode_tag_ids = fields.Selection(MANY2MANY_MODES, 'Change Tags', default='none', required=True)
    tag_ids = fields.Many2many('video.production.tag', string='Tags')

    @api.model
    def _bulk_layout(self):
        return [
            (_('Production Details'), [
                'company_ids', 'stage_id', 'kanban_state', 'video_type', 'partner_id', 'tag_ids']),
            (_('People'), ['producer_id', 'editor_id', 'thumbnail_artist_id']),
            (_('Schedule'), ['date_planned_shoot', 'date_planned_edit', 'date_planned_publish', 'date_published']),
        ]


class VideoShootBulkUpdate(models.TransientModel):
    _name = 'video.shoot.bulk.update'
    _description = 'Bulk Update Shoots'
    _inherit = ['video.bulk.update.mixin']
    _bulk_model = 'video.shoot'
    _bulk_required = ('state',)

    update_state = fields.Boolean('Change Status')
    state = fields.Selection(lambda self: self._bulk_selection('state'), 'Status')

    @api.model
    def _bulk_layout(self):
        return [(_('Shoot Details'), ['company_ids', 'state'])]

    def _bulk_write(self, records, vals):
        status = vals.pop('state', None)
        if status == 'cancelled':
            records.action_cancel()
        elif status:
            self._bulk_check_status(records, status, ('confirmed', 'completed'))
            records.write({'state': status})
        super()._bulk_write(records, vals)


class VideoEditJobBulkUpdate(models.TransientModel):
    _name = 'video.edit.job.bulk.update'
    _description = 'Bulk Update Edit Jobs'
    _inherit = ['video.bulk.update.mixin']
    _bulk_model = 'video.edit.job'
    _bulk_required = ('state', 'delivery_format')

    update_editor_id = fields.Boolean('Change Assigned Editor')
    editor_id = _users('Assigned Editor')
    update_state = fields.Boolean('Change Status')
    state = fields.Selection(lambda self: self._bulk_selection('state'), 'Status')
    update_date_deadline = fields.Boolean('Change Deadline')
    date_deadline = fields.Date('Deadline')
    update_delivery_format = fields.Boolean('Change Delivery Format')
    delivery_format = fields.Selection(lambda self: self._bulk_selection('delivery_format'), 'Delivery Format')

    @api.model
    def _bulk_layout(self):
        return [
            (_('Assignment'), ['company_ids', 'editor_id', 'date_deadline']),
            (_('Delivery'), ['state', 'delivery_format']),
        ]

    def _bulk_write(self, records, vals):
        if vals.get('state'):
            self._bulk_check_status(records, vals['state'], ('approved', 'done'))
        super()._bulk_write(records, vals)


class VideoReviewBulkUpdate(models.TransientModel):
    _name = 'video.review.bulk.update'
    _description = 'Bulk Update Reviews'
    _inherit = ['video.bulk.update.mixin']
    _bulk_model = 'video.review'
    _bulk_required = ('state', 'review_type')

    update_state = fields.Boolean('Change Status')
    state = fields.Selection(lambda self: self._bulk_selection('state'), 'Status')
    update_review_type = fields.Boolean('Change Review Type')
    review_type = fields.Selection(lambda self: self._bulk_selection('review_type'), 'Review Type')
    update_request_owner_id = fields.Boolean('Change Requested By')
    request_owner_id = _users('Requested By')
    update_deadline = fields.Boolean('Change Deadline')
    deadline = fields.Date('Deadline')

    @api.model
    def _bulk_layout(self):
        return [
            (_('Review Details'), ['company_ids', 'review_type', 'request_owner_id']),
            (_('Progress'), ['state', 'deadline']),
        ]

    def _bulk_write(self, records, vals):
        status = vals.pop('state', None)
        # First, so the activities of a submitted review get the new deadline.
        super()._bulk_write(records, vals)
        records = records.filtered(lambda r: r.state != status)
        if not status or not records:
            return
        self._bulk_check_status(records, status, ('approved', 'refused'))
        if status == 'in_review':
            records.action_submit()
        elif status == 'pending':
            records.action_reset_to_pending()
        elif status == 'cancelled':
            records.action_cancel()
        else:
            records.approver_ids.filtered(lambda a: a.user_id == self.env.user).write({
                'status': status, 'date_acted': fields.Datetime.now()})
            records.write({'state': status})


class VideoMetadataBulkUpdate(models.TransientModel):
    _name = 'video.metadata.bulk.update'
    _description = 'Bulk Update Metadata'
    _inherit = ['video.bulk.update.mixin']
    _bulk_model = 'video.metadata'
    _bulk_required = ('visibility',)

    update_youtube_category = fields.Boolean('Change Category')
    youtube_category = fields.Selection(lambda self: self._bulk_selection('youtube_category'), 'Category')
    update_platform_id = fields.Boolean('Change Platform')
    platform_id = fields.Many2one('video.platform', 'Platform')
    update_channel_id = fields.Boolean('Change Channel')
    channel_id = fields.Many2one('video.platform.channel', 'Channel', domain="[('platform_id', '=?', platform_id)]")
    update_playlist_id = fields.Boolean('Change Playlist')
    playlist_id = fields.Many2one(
        'video.platform.playlist', 'Playlist',
        domain="[('platform_id', '=?', platform_id), '|', ('channel_id', '=', False), ('channel_id', '=?', channel_id)]")
    update_language = fields.Boolean('Change Language')
    language = fields.Char('Language', help='ISO 639-1 language code (e.g. en, fr, de).')
    update_visibility = fields.Boolean('Change Visibility')
    visibility = fields.Selection(lambda self: self._bulk_selection('visibility'), 'Visibility')
    update_made_for_kids = fields.Boolean('Change Made for Kids')
    made_for_kids = fields.Selection(YES_NO, 'Made for Kids (COPPA)')
    update_age_restricted = fields.Boolean('Change Age Restricted')
    age_restricted = fields.Selection(YES_NO, 'Age Restricted')
    update_allow_comments = fields.Boolean('Change Allow Comments')
    allow_comments = fields.Selection(YES_NO, 'Allow Comments')
    update_allow_ratings = fields.Boolean('Change Allow Ratings / Likes')
    allow_ratings = fields.Selection(YES_NO, 'Allow Ratings / Likes')
    update_scheduled_publish_dt = fields.Boolean('Change Scheduled Publish Date/Time')
    scheduled_publish_dt = fields.Datetime('Scheduled Publish Date/Time')

    @api.model
    def _bulk_layout(self):
        return [
            (_('Classification'), [
                'company_ids', 'youtube_category', 'platform_id', 'channel_id', 'playlist_id', 'language']),
            (_('Visibility & Settings'), [
                'visibility', 'made_for_kids', 'age_restricted', 'allow_comments', 'allow_ratings',
                'scheduled_publish_dt']),
        ]

    @api.onchange('platform_id')
    def _onchange_platform_id(self):
        if self.platform_id and self.channel_id.platform_id != self.platform_id:
            self.channel_id = False
        if self.platform_id and self.playlist_id.platform_id != self.platform_id:
            self.playlist_id = False

    @api.onchange('channel_id')
    def _onchange_channel_id(self):
        if self.channel_id and self.playlist_id.channel_id not in (self.channel_id, self.env['video.platform.channel']):
            self.playlist_id = False

    def _bulk_values(self):
        """A Channel or Playlist also sets the Platform (and Channel) it is on."""
        vals = super()._bulk_values()
        playlist = self.playlist_id if vals.get('playlist_id') else self.playlist_id.browse()
        channel = self.channel_id if vals.get('channel_id') else playlist.channel_id
        if channel and not vals.get('channel_id') and 'channel_id' not in vals:
            vals['channel_id'] = channel.id
        platform = channel.platform_id or playlist.platform_id
        if platform and 'platform_id' not in vals:
            vals['platform_id'] = platform.id
        if ((platform and vals['platform_id'] != platform.id)
                or (playlist and playlist.platform_id != platform)
                or (playlist.channel_id and vals['channel_id'] != playlist.channel_id.id)):
            raise UserError(_('The Platform, Channel and Playlist you chose don\'t belong together.'))
        return vals

    def _bulk_write(self, records, vals):
        super()._bulk_write(records, vals)
        # What a record keeps must still belong to its new Platform / Channel.
        if 'platform_id' in vals and 'channel_id' not in vals:
            records.filtered(lambda r: r.channel_id and r.channel_id.platform_id != r.platform_id).channel_id = False
        if {'platform_id', 'channel_id'} & set(vals) and 'playlist_id' not in vals:
            records.filtered(lambda r: r.playlist_id and (
                r.playlist_id.platform_id != r.platform_id
                or r.playlist_id.channel_id and r.playlist_id.channel_id != r.channel_id)).playlist_id = False
