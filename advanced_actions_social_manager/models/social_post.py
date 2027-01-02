import re

from odoo import fields, models


class SocialPost(models.Model):
    _inherit = 'social.post'

    action_ids = fields.One2many('advanced.action', 'social_post_id', string='Actions')
    action_count = fields.Integer('Action Count', compute='_compute_action_count')

    def _compute_action_count(self):
        Action = self.env['advanced.action']
        counts = {}
        if Action.has_access('read'):
            counts = dict(Action._read_group(
                [('social_post_id', 'in', self.ids), ('state', 'in', ('open', 'in_progress'))],
                ['social_post_id'], ['__count']))
        for post in self:
            post.action_count = counts.get(post, 0)

    def action_open_actions(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(
            'advanced_actions_social_manager.action_advanced_action_social')
        action.update({
            'name': self.env._('%s – Actions', self.name),
            'domain': [('social_post_id', '=', self.id)],
            'context': {'default_social_post_id': self.id, 'search_default_open': 1},
        })
        return action

    def action_accept_proposal(self):
        proposals = self.filtered(lambda p: p.state in ('proposed', 'dismissed'))
        result = super().action_accept_proposal()
        proposals._create_actions_from_items()
        return result

    def _merge_move_related(self, target):
        super()._merge_move_related(target)
        self.with_context(active_test=False).action_ids.write({'social_post_id': target.id})

    def _create_actions_from_items(self):
        """An Action for each line of the AI's action items, once per post."""
        Action = self.env['advanced.action'].sudo()
        vals_list = []
        for post in self.sudo():
            if post.with_context(active_test=False).action_ids:
                continue
            for line in (post.ai_action_items or '').splitlines():
                title = re.sub(r'^\s*(?:[-*•]|\d+[.)])\s*', '', line).strip()
                if title:
                    vals_list.append({
                        'name': title,
                        'social_post_id': post.id,
                        'user_ids': [(6, 0, self.env.user.ids)],
                        'date_deadline': Action._date_to_deadline(post.ai_suggested_date, self.env.user),
                    })
        return Action.create(vals_list)
