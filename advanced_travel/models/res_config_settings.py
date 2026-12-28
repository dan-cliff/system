from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    travel_admin_self_approval = fields.Boolean(related='company_id.travel_admin_self_approval', readonly=False)
    travel_portal_requests = fields.Boolean(related='company_id.travel_portal_requests', readonly=False)
