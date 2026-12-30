from odoo.tools import plaintext2html

from . import models


def post_init_hook(env):
    """Move Hazards' own actions into Actions."""
    Action = env['advanced.action']

    def vals(old):
        description = old.description or ''
        if old.completion_notes:
            description += plaintext2html(old.completion_notes)
        return {
            'name': old.name,
            'description': description,
            'hazard_id': old.hazard_id.id,
            'hazard_control_type_id': old.control_type_id.id,
            'priority': old.priority or '0',
            'user_ids': [(6, 0, old.user_id.ids)],
            'date_deadline': Action._date_to_deadline(old.date_deadline, old.user_id or old.create_uid),
            'state': old.state,
            'date_done': old.date_done,
            'active': old.active,
            'company_id': old.hazard_id.company_id.id,
        }

    Action._transfer_records(
        env['hazard.action'].with_context(active_test=False).search([]), 'advanced.action', vals)


def uninstall_hook(env):
    """Move the hazards' actions back to Hazards' own actions, and point its
    Actions menu back at them."""
    Action = env['advanced.action']

    def vals(action):
        user = action.user_ids[:1] or action.create_uid
        return {
            'name': action.name,
            'description': action.description,
            'hazard_id': action.hazard_id.id,
            'control_type_id': action.hazard_control_type_id.id,
            'priority': action.priority or '0',
            'user_id': user.id,
            'date_deadline': Action._deadline_to_date(action.date_deadline, user),
            'state': action.state,
            'date_done': action.date_done,
            'active': action.active,
        }

    actions = Action.with_context(active_test=False).search([('hazard_id', '!=', False)])
    Action._transfer_records(actions, 'hazard.action', vals)
    menu = env.ref('hazard_management.menu_hazard_actions', raise_if_not_found=False)
    old_action = env.ref('hazard_management.action_hazard_action', raise_if_not_found=False)
    if menu and old_action:
        menu.action = old_action
