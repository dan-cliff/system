from odoo import _, api, fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    am_email_from = fields.Char(
        "Default From Address", config_parameter='advanced_marketing.email_from',
        help="Used for new mailings. Leave empty to use the company's address.")
    am_email_engine = fields.Char("Emails Are Sent With", compute='_compute_am_engines')
    am_sms_engine = fields.Char("Texts Are Sent With", compute='_compute_am_engines')

    @api.depends('company_id')
    def _compute_am_engines(self):
        Mailing = self.env['advanced.marketing.mailing']
        for settings in self:
            settings.am_email_engine = Mailing._email_engine()
            settings.am_sms_engine = Mailing._sms_engine(settings.company_id)

    def action_am_import(self):
        return {
            'type': 'ir.actions.act_window', 'name': _("Bring Over Marketing Data"), 'target': 'new',
            'res_model': 'advanced.marketing.legacy.import', 'views': [(False, 'form')],
        }
