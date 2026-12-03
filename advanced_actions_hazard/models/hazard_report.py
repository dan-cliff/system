from odoo import fields, models
from odoo.tools import plaintext2html


class HazardReport(models.Model):
    _inherit = 'hazard.report'

    # The hazard's actions live in the Actions app.
    action_ids = fields.One2many('advanced.action', 'hazard_id', string='Actions')

    def action_open_actions(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self._action_window_name(),
            'res_model': 'advanced.action',
            'view_mode': 'list,kanban,form',
            'views': [
                (self.env.ref('advanced_actions_hazard.view_advanced_action_list_hazard').id, 'list'),
                (False, 'kanban'), (False, 'form'),
            ],
            'domain': [('hazard_id', '=', self.id)],
            'context': {'default_hazard_id': self.id, 'default_source_app': 'hazard'},
        }

    def _create_hazard_actions(self, recommendations):
        """Raise the actions in the Actions app, linked to this hazard."""
        self.ensure_one()
        Action = self.env['advanced.action']
        vals_list = []
        for rec in recommendations:
            user = self.env['res.users'].browse(rec['user_id']) if rec.get('user_id') else \
                self._action_default_user()
            vals_list.append({
                'hazard_id': self.id,
                'name': rec['name'],
                'description': plaintext2html(rec.get('description') or ''),
                'hazard_control_type_id': rec.get('control_type_id') or False,
                'priority': rec.get('priority') or '0',
                'user_ids': [(6, 0, user.ids)],
                'date_deadline': Action._date_to_deadline(self._action_due_date(rec.get('days')), user),
            })
        return Action.create(vals_list)
