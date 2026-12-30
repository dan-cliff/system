from odoo import fields, models


class SocialPlatform(models.Model):
    _name = 'social.platform'
    _inherit = ['social.platform', 'advanced.accounts.mixin']

    adv_account_id = fields.Many2one(string='Paying Account', tracking=True)
    adv_contact_id = fields.Many2one(string='Paying Contact', tracking=True)
