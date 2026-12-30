from odoo import fields, models


class TravelApproval(models.Model):
    """One approval a trip needs. Written by the workflow only."""
    _name = 'travel.approval'
    _description = 'Travel Approval'
    _order = 'trip_id, id'
    _rec_name = 'route'

    trip_id = fields.Many2one('travel.trip', string='Trip', required=True, index=True, ondelete='cascade')
    approver_id = fields.Many2one('res.users', string='Approver', index=True,
                                  help='Empty: anyone with Trips: Approve Any.')
    route = fields.Char(string='Why Them', required=True)
    state = fields.Selection(
        [('pending', 'Waiting'), ('approved', 'Approved'), ('refused', 'Refused')],
        string='Status', default='pending', required=True)
    decided_by_id = fields.Many2one('res.users', string='Decided By')
    decided_date = fields.Datetime(string='Decided On')
