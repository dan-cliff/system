from odoo import fields, models


class AccountMove(models.Model):
    _name = 'account.move'
    _inherit = ['account.move', 'em.event.link.mixin']

    em_registration_id = fields.Many2one(
        'em.registration', string='Event Registration', index='btree_not_null', ondelete='set null', readonly=True)

    def action_view_em_registration(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': self.env._('Event Registration'), 'res_model': 'em.registration',
            'res_id': self.em_registration_id.id, 'view_mode': 'form', 'views': [(False, 'form')],
        }
