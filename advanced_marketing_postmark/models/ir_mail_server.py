from odoo import models

PARAM_STREAM = 'advanced_marketing_postmark.stream_id'


class IrMailServer(models.Model):
    _inherit = 'ir.mail_server'

    def _postmark_prepare_payload(self, message, model, res_id, mail_message_id):
        payload, stream = super()._postmark_prepare_payload(message, model, res_id, mail_message_id)
        if mail_message_id and self.env['mail.mail'].sudo().search_count(
                [('mail_message_id', '=', mail_message_id), ('is_marketing', '=', True)], limit=1):
            stream_id = self.env['ir.config_parameter'].sudo().get_param(PARAM_STREAM)
            marketing = self.env['postmark.message.stream'].sudo().browse(int(stream_id or 0)).exists()
            if marketing.active:
                stream = marketing
                payload['MessageStream'] = marketing.stream_id
        return payload, stream
