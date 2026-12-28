from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    # The Checklists support app is auto_install, which only applies when an
    # app is installed: install it here for databases that have both already.
    env = api.Environment(cr, SUPERUSER_ID, {})
    modules = {
        module.name: module for module in env['ir.module.module'].search(
            [('name', 'in', ('checklists', 'workflow_automation_checklists'))])
    }
    checklists = modules.get('checklists')
    bridge = modules.get('workflow_automation_checklists')
    if (checklists and checklists.state in ('installed', 'to upgrade', 'to install')
            and bridge and bridge.state == 'uninstalled'):
        bridge.button_install()
