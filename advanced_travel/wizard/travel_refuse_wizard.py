from odoo import fields, models


class TravelRefuseWizard(models.TransientModel):
    _name = 'travel.refuse.wizard'
    _description = 'Refuse Trips'

    trip_ids = fields.Many2many('travel.trip', string='Trips', required=True)
    reason = fields.Text(string='Reason', required=True)

    def action_refuse(self):
        self.trip_ids._do_refuse(self.reason)
        return {'type': 'ir.actions.act_window_close'}
