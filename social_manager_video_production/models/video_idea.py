from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import html2plaintext, plaintext2html

from .video_platform import video_sync_enabled

# The post is still a proposal; once progressed it has a life of its own.
PROPOSAL_STATES = ('proposed', 'dismissed')


class VideoIdea(models.Model):
    _inherit = 'video.idea'

    channel_ids = fields.Many2many(
        'video.platform.channel', 'video_idea_channel_rel', 'idea_id', 'channel_id', string='Channels',
        tracking=True,
        help='Where the video is meant to go. An idea for a Channel synced with Social Manager gets a '
             'Proposed Post there.')
    social_post_id = fields.Many2one('social.post', string='Social Manager Post', readonly=True, copy=False,
                                     ondelete='set null', index='btree_not_null')
    is_social_synced = fields.Boolean(string='Synced with Social Manager', compute='_compute_is_social_synced')
    social_post_status = fields.Char(compute='_compute_is_social_synced')

    _social_post_unique = models.Constraint(
        'UNIQUE(social_post_id)', 'This post is already linked to another Video Idea.')

    @api.depends('social_post_id.state')
    def _compute_is_social_synced(self):
        enabled = video_sync_enabled(self.env)
        states = dict(self.env['social.post']._fields['state']._description_selection(self.env))
        for idea in self:
            post = idea.sudo().social_post_id
            idea.is_social_synced = enabled and post.state in PROPOSAL_STATES
            idea.social_post_status = states.get(post.state, '')

    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        ideas = super().create(vals_list)
        ideas._sync_to_social_post()
        return ideas

    def write(self, vals):
        result = super().write(vals)
        if {'name', 'description', 'channel_ids', 'stage_id', 'active'} & set(vals):
            self._sync_to_social_post(set(vals))
        return result

    def unlink(self):
        posts = self.env['social.post'].sudo()
        if self._social_sync_active():
            posts = self.sudo().social_post_id.filtered(lambda p: p.state in PROPOSAL_STATES)
        result = super().unlink()
        if posts:
            posts.with_context(social_video_sync=True).unlink()
        return result

    def _social_sync_active(self):
        # The context key marks a write that is itself the sync, which must not come back.
        return not self.env.context.get('social_video_sync') and video_sync_enabled(self.env)

    def _is_not_pursued(self):
        self.ensure_one()
        stage = self.env.ref('video_production.video_idea_stage_archived', raise_if_not_found=False)
        return bool(stage) and self.stage_id == stage

    def _sync_to_social_post(self, changed=None):
        """Bring the Proposed Post in line with the idea's `changed` fields (all when None),
        creating it for an idea that has just been given a synced Channel."""
        if not self._social_sync_active():
            return
        for idea in self.sudo().with_context(social_video_sync=True):
            post = idea.social_post_id
            social_channels = idea.channel_ids.social_channel_id
            if not post:
                if (social_channels and idea.active and not idea._is_not_pursued()
                        and (changed is None or 'channel_ids' in changed)):
                    idea.social_post_id = post.create({
                        'name': idea.name,
                        'message': idea._social_message(),
                        'state': 'proposed',
                        'user_id': idea.author_id.id,
                        'company_ids': [(6, 0, social_channels.company_id.ids)],
                        'channel_ids': [(6, 0, social_channels.ids)],
                    })
                continue
            if post.state not in PROPOSAL_STATES:
                continue
            vals = {}
            if (changed is None or 'name' in changed) and post.name != idea.name:
                vals['name'] = idea.name
            if changed is None or 'description' in changed:
                message = idea._social_message()
                if (post.message or '').strip() != message:
                    vals['message'] = message
            if changed is None or 'channel_ids' in changed:
                current = post._all_linked('channel_ids')
                # Only the shared Channels: the post's Facebook Page, say, is none of the idea's business.
                shared = current._video_channels().social_channel_id
                if shared != social_channels:
                    vals['channel_ids'] = [(3, c.id) for c in shared - social_channels] + [
                        (4, c.id) for c in social_channels - shared]
                    vals['company_ids'] = [(4, c.id) for c in (social_channels - shared).company_id]
            if changed is None or 'stage_id' in changed:
                state = 'dismissed' if idea._is_not_pursued() else 'proposed'
                if post.state != state:
                    vals['state'] = state
            if (changed is None or 'active' in changed) and post.active != idea.active:
                vals['active'] = idea.active
            if vals:
                post.write(vals)

    def _social_message(self):
        self.ensure_one()
        return html2plaintext(self.description or '', include_references=False).strip()

    def action_open_social_post(self):
        self.ensure_one()
        post = self.sudo().social_post_id
        companies = post._all_linked('company_ids')
        if companies and not companies & self.env.companies:
            raise UserError('The post belongs to %s. Switch that company on in the company switcher to open it.'
                            % ', '.join(companies.mapped('name')))
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'social.post',
            'res_id': post.id,
            'views': [(False, 'form')],
        }

    @api.model
    def _description_from_post(self, message):
        return plaintext2html(message) if message else False
