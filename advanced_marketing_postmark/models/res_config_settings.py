from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    am_postmark_stream_id = fields.Many2one(
        'postmark.message.stream', string="Postmark Stream", config_parameter='advanced_marketing_postmark.stream_id',
        domain=[('stream_type', '=', 'Broadcasts')],
        help="The broadcast stream marketing emails go through when Postmark sends them. "
             "Leave empty to use Postmark's default stream.")
