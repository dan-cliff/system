from odoo import api, fields, models

# Integration modules: (settings key, module of the integration, app it needs).
INTEGRATIONS = [
    ('asset', 'contractor_management_asset', 'asset_management'),
    ('injury', 'contractor_management_injury', 'injury_management'),
    ('accounting', 'contractor_management_accounting', 'advanced_accounting'),
    ('project', 'contractor_management_project', 'advanced_projects'),
    ('hazard', 'contractor_management_hazard', 'hazard_management'),
    ('video', 'contractor_management_video', 'video_production'),
    ('actions', 'advanced_actions_contractor', 'advanced_actions'),
    ('incident', 'contractor_management_incident', 'incident_management'),
    ('helpdesk', 'contractor_management_helpdesk', 'helpdesk_management'),
    ('dangerous_goods', 'contractor_management_dangerous_goods', 'dangerous_goods'),
    ('checklists', 'contractor_management_checklists', 'checklists'),
    ('signr', 'contractor_management_signr', 'signr'),
    ('workflow', 'contractor_management_workflow', 'workflow_automation'),
    ('risk', 'contractor_management_risk', 'risk_management'),
    ('purchasing', 'contractor_management_purchasing', 'advanced_purchasing'),
    ('onsite', 'contractor_management_onsite', 'advanced_attendance'),
    ('learning', 'contractor_management_learning', 'learning_management'),
]


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    contractor_expiry_warning_days = fields.Integer(
        'Expiry Warning (Days)', default=30,
        config_parameter='contractor_management.expiry_warning_days',
        help='How many days before a document expires the Responsible is reminded to renew it.')

    # Each integration is its own module, installed when switched on. The
    # switch only shows when the app it integrates with is installed.
    module_contractor_management_asset = fields.Boolean('Contractors in Assets')
    module_contractor_management_injury = fields.Boolean('Contractors in Injury Management')
    module_contractor_management_accounting = fields.Boolean('Contractors in Accounting')
    module_contractor_management_project = fields.Boolean('Contractors in Project')
    module_contractor_management_hazard = fields.Boolean('Contractors in Hazards')
    module_contractor_management_video = fields.Boolean('Contractors in Video Production')
    module_advanced_actions_contractor = fields.Boolean('Contractors in Actions')
    module_contractor_management_incident = fields.Boolean('Contractors in Incidents')
    module_contractor_management_helpdesk = fields.Boolean('Contractors in Helpdesk')
    module_contractor_management_dangerous_goods = fields.Boolean('Contractors in Dangerous Goods')
    module_contractor_management_checklists = fields.Boolean('Contractors in Checklists')
    module_contractor_management_signr = fields.Boolean("Contractors in Sign'r")
    module_contractor_management_workflow = fields.Boolean('Contractors in Workflow Engine')
    module_contractor_management_risk = fields.Boolean('Contractors in Risk Management')
    module_contractor_management_purchasing = fields.Boolean('Contractors in Purchasing')
    module_contractor_management_onsite = fields.Boolean('Contractors in On Site')
    module_contractor_management_learning = fields.Boolean('Contractors in Learning')

    contractor_asset_installed = fields.Boolean(compute='_compute_contractor_apps_installed')
    contractor_injury_installed = fields.Boolean(compute='_compute_contractor_apps_installed')
    contractor_accounting_installed = fields.Boolean(compute='_compute_contractor_apps_installed')
    contractor_project_installed = fields.Boolean(compute='_compute_contractor_apps_installed')
    contractor_hazard_installed = fields.Boolean(compute='_compute_contractor_apps_installed')
    contractor_video_installed = fields.Boolean(compute='_compute_contractor_apps_installed')
    contractor_actions_installed = fields.Boolean(compute='_compute_contractor_apps_installed')
    contractor_incident_installed = fields.Boolean(compute='_compute_contractor_apps_installed')
    contractor_helpdesk_installed = fields.Boolean(compute='_compute_contractor_apps_installed')
    contractor_dangerous_goods_installed = fields.Boolean(compute='_compute_contractor_apps_installed')
    contractor_checklists_installed = fields.Boolean(compute='_compute_contractor_apps_installed')
    contractor_signr_installed = fields.Boolean(compute='_compute_contractor_apps_installed')
    contractor_workflow_installed = fields.Boolean(compute='_compute_contractor_apps_installed')
    contractor_risk_installed = fields.Boolean(compute='_compute_contractor_apps_installed')
    contractor_purchasing_installed = fields.Boolean(compute='_compute_contractor_apps_installed')
    contractor_onsite_installed = fields.Boolean(compute='_compute_contractor_apps_installed')
    contractor_learning_installed = fields.Boolean(compute='_compute_contractor_apps_installed')
    contractor_any_app_installed = fields.Boolean(compute='_compute_contractor_apps_installed')

    @api.depends_context('uid')
    def _compute_contractor_apps_installed(self):
        apps = [app for _key, _module, app in INTEGRATIONS]
        installed = set(self.env['ir.module.module'].sudo().search(
            [('name', 'in', apps), ('state', '=', 'installed')]).mapped('name'))
        for settings in self:
            for key, _module, app in INTEGRATIONS:
                settings[f'contractor_{key}_installed'] = app in installed
            settings.contractor_any_app_installed = bool(installed)
