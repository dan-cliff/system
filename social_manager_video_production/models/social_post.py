from markupsafe import Markup

from odoo import api, fields, models

from .video_idea import PROPOSAL_STATES
from .video_platform import video_sync_enabled


class SocialPost(models.Model):
    _inherit = 'social.post'

    video_idea_ids = fields.One2many('video.idea', 'social_post_id', string='Video Ideas',
                                     context={'active_test': False})
    video_idea_id = fields.Many2one('video.idea', string='Video Idea', compute='_compute_video_idea_id',
                                    compute_sudo=True)
    is_video_synced = fields.Boolean(string='Synced with Video Production', compute='_compute_video_idea_id',
                                     compute_sudo=True)

    @api.depends('video_idea_ids', 'state')
    def _compute_video_idea_id(self):
        enabled = video_sync_enabled(self.env)
        for post in self:
            post.video_idea_id = post.video_idea_ids[:1]
            post.is_video_synced = enabled and bool(post.video_idea_id) and post.state in PROPOSAL_STATES

    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        posts = super().create(vals_list)
        posts._sync_to_video_idea()
        return posts

    def write(self, vals):
        result = super().write(vals)
        if {'name', 'message', 'channel_ids', 'company_ids', 'state', 'active'} & set(vals):
            self._sync_to_video_idea(set(vals))
        return result

    def unlink(self):
        ideas = self.env['video.idea'].sudo()
        if ideas._social_sync_active():
            # An idea that became a production is kept, as the production refers to it.
            ideas = self.sudo().filtered(lambda p: p.state in PROPOSAL_STATES).video_idea_ids.filtered(
                lambda idea: not idea.production_id)
        result = super().unlink()
        if ideas:
            ideas.with_context(social_video_sync=True).unlink()
        return result

    def _sync_to_video_idea(self, changed=None):
        """Bring the Video Idea in line with the post's `changed` fields (all when None), creating
        it for a proposal that has just been given a synced Page / Channel."""
        Idea = self.env['video.idea'].sudo().with_context(social_video_sync=True)
        if not self.env['video.idea']._social_sync_active():
            return
        not_pursued = self.env.ref('video_production.video_idea_stage_archived', raise_if_not_found=False)
        for post in self.sudo():
            idea = Idea.with_context(active_test=False).search([('social_post_id', '=', post.id)], limit=1)
            video_channels = post._all_linked('channel_ids')._video_channels()
            if not idea:
                if (video_channels and post.active and post.state == 'proposed'
                        and (changed is None or {'channel_ids', 'state'} & changed)):
                    Idea.create({
                        'name': post.name,
                        'description': Idea._description_from_post(post.message),
                        'author_id': post.user_id.id,
                        'company_ids': [(6, 0, post._all_linked('company_ids').ids)],
                        'channel_ids': [(6, 0, video_channels.ids)],
                        'social_post_id': post.id,
                    })
                continue
            vals = {}
            if changed is None or 'state' in changed:
                # Also when a dismissed proposal is restored, which makes it a draft.
                if post.state == 'dismissed':
                    if not_pursued and idea.stage_id != not_pursued:
                        vals['stage_id'] = not_pursued.id
                elif idea._is_not_pursued():
                    vals['stage_id'] = idea._default_stage().id
            if post.state in PROPOSAL_STATES:
                if (changed is None or 'name' in changed) and idea.name != post.name:
                    vals['name'] = post.name
                if ((changed is None or 'message' in changed)
                        and idea._social_message() != (post.message or '').strip()):
                    vals['description'] = Idea._description_from_post(post.message)
                if changed is None or 'channel_ids' in changed:
                    shared = idea.channel_ids.filtered('social_channel_id')
                    if shared != video_channels:
                        vals['channel_ids'] = [(3, c.id) for c in shared - video_channels] + [
                            (4, c.id) for c in video_channels - shared]
                if changed is None or {'channel_ids', 'company_ids'} & changed:
                    # Only added, so whoever works on the post can open its idea. An idea without
                    # companies is already shared with all of them.
                    companies = idea._all_companies()
                    missing = post._all_linked('company_ids') - companies
                    if companies and missing:
                        vals['company_ids'] = [(4, c.id) for c in missing]
                if (changed is None or 'active' in changed) and idea.active != post.active:
                    vals['active'] = post.active
            if vals:
                idea.write(vals)

    @api.model
    def _sync_all_video_ideas(self):
        """When the integration is switched on: pair up what isn't yet, and bring existing pairs in
        line with whichever side was changed last."""
        Idea = self.env['video.idea'].sudo().with_context(active_test=False)
        for idea in Idea.search([('social_post_id', '!=', False)]):
            if idea.write_date > idea.social_post_id.write_date:
                idea._sync_to_social_post()
            else:
                idea.social_post_id._sync_to_video_idea()
        Idea.search([('social_post_id', '=', False), ('production_id', '=', False),
                     ('channel_ids.social_channel_id', '!=', False)])._sync_to_social_post()
        self.sudo().search([('state', '=', 'proposed'), ('video_idea_ids', '=', False)])._sync_to_video_idea()

    def _merge_move_related(self, target):
        """The kept proposal takes over a merged one's idea if it has none; the ideas of the others
        are deleted with them, leaving a note on the kept idea."""
        super()._merge_move_related(target)
        ideas = self.sudo().video_idea_ids.with_context(social_video_sync=True)
        kept = target.sudo().video_idea_ids[:1] or ideas.sorted('id')[:1]
        if not kept or not video_sync_enabled(self.env):
            return
        others = ideas - kept
        if others:
            kept.message_post(body=Markup('Merged into this idea:%s') % Markup().join(
                Markup('<p><b>%s</b></p><ul>%s</ul>') % (idea.name, Markup().join(
                    Markup('<li>%s: %s</li>') % (label, value) for label, value in (
                        ('Topic / Niche', idea.niche), ('Target Audience', idea.target_audience),
                        ('SEO Keywords', idea.keywords), ('Concept', idea._social_message())) if value))
                for idea in others))
        if kept.social_post_id != target:
            kept.social_post_id = target
            target.with_context(social_video_sync=False)._sync_to_video_idea()

    def action_open_video_idea(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'video.idea',
            'res_id': self.video_idea_id.id,
            'views': [(False, 'form')],
        }
