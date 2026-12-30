from odoo import fields, models


class ResUsers(models.Model):
    _inherit = 'res.users'

    social_page_permission = fields.Boolean(
        string='Has a Social Platform / Page Permission', compute='_compute_social_page_permission',
        help='Holds at least one per Platform or per Page / Channel permission. Used by the record '
             'rules of posts that have no Page / Channel yet.')

    def _compute_social_page_permission(self):
        category = self.env.ref('social_manager.module_category_social_manager_access', raise_if_not_found=False)
        for user in self:
            user.social_page_permission = bool(category) and category in user.sudo().all_group_ids.privilege_id.category_id
