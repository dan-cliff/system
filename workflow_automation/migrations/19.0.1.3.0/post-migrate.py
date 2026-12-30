from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    # The home screen app is gone. Odoo removes its menus after this script
    # and turns any menu still under them (e.g. added by Report Builder) into
    # an app of its own, so move those to the Settings menu first.
    env = api.Environment(cr, SUPERUSER_ID, {'active_test': False})
    settings_menu = env.ref('workflow_automation.menu_wf_root_technical')
    removed = env['ir.ui.menu']
    for name in ('menu_wf_app_root', 'menu_wf_automations', 'menu_wf_execution_logs'):
        removed |= env.ref('workflow_automation.%s' % name, raise_if_not_found=False) or removed
    env['ir.ui.menu'].search([
        ('parent_id', 'in', removed.ids), ('id', 'not in', removed.ids),
    ]).write({'parent_id': settings_menu.id})
