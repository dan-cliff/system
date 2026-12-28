from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    travel_admin_self_approval = fields.Boolean(
        string='Administrators Approve Their Own Trips',
        help='Let Travel Administrators approve trips they requested or travel on. '
             'Off: someone else always has to approve.')
    travel_portal_requests = fields.Boolean(
        string='Requests from the Portal', default=True,
        help='People with a portal login linked to their employee can request trips on the portal.')
