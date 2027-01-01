from odoo import api, fields, models

# Integration modules: (settings key, module of the integration, app it needs).
INTEGRATIONS = [
    ('accounting', 'event_management_accounting', 'advanced_accounting'),
    ('pos', 'event_management_pos', 'point_of_sale'),
    ('travel', 'event_management_travel', 'advanced_travel'),
    ('helpdesk', 'event_management_helpdesk', 'helpdesk_management'),
    ('onsite', 'event_management_onsite', 'advanced_attendance'),
    ('signr', 'event_management_signr', 'signr'),
    ('purchasing', 'event_management_purchasing', 'advanced_purchasing'),
    ('risk', 'event_management_risk', 'risk_management'),
    ('timesheet', 'event_management_timesheet', 'advanced_timesheet'),
    ('rostering', 'event_management_rostering', 'advanced_rostering'),
]


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    em_hold_minutes = fields.Integer(
        'Hold Places (Minutes)', default=30, config_parameter='event_management.hold_minutes',
        help='How long places are held for someone who has them in their cart but has not paid.')
    em_reminder_days = fields.Integer(
        'Reminder (Days Before)', config_parameter='event_management.reminder_days',
        help='How many days before an event its attendees and vendors get a reminder. 0 sends none.')
    em_series_months = fields.Integer(
        'Repeating Events (Months Ahead)', default=6, config_parameter='event_management.series_months',
        help='Events that repeat without an end are made this many months ahead.')

    # Each integration is its own module, installed when switched on. The
    # switch only shows when the app it integrates with is installed.
    module_event_management_accounting = fields.Boolean('Events in Accounting')
    module_event_management_pos = fields.Boolean('Events in Point of Sale')
    module_event_management_travel = fields.Boolean('Events in Travel')
    module_event_management_helpdesk = fields.Boolean('Events in Helpdesk')
    module_event_management_onsite = fields.Boolean('Events in On Site')
    module_event_management_signr = fields.Boolean("Events in Sign'r")
    module_event_management_purchasing = fields.Boolean('Events in Purchasing')
    module_event_management_risk = fields.Boolean('Events in Risk Management')
    module_event_management_timesheet = fields.Boolean('Events in Timesheets')
    module_event_management_rostering = fields.Boolean('Events in Rostering')

    em_accounting_installed = fields.Boolean(compute='_compute_em_apps_installed')
    em_pos_installed = fields.Boolean(compute='_compute_em_apps_installed')
    em_travel_installed = fields.Boolean(compute='_compute_em_apps_installed')
    em_helpdesk_installed = fields.Boolean(compute='_compute_em_apps_installed')
    em_onsite_installed = fields.Boolean(compute='_compute_em_apps_installed')
    em_signr_installed = fields.Boolean(compute='_compute_em_apps_installed')
    em_purchasing_installed = fields.Boolean(compute='_compute_em_apps_installed')
    em_risk_installed = fields.Boolean(compute='_compute_em_apps_installed')
    em_timesheet_installed = fields.Boolean(compute='_compute_em_apps_installed')
    em_rostering_installed = fields.Boolean(compute='_compute_em_apps_installed')
    em_any_app_installed = fields.Boolean(compute='_compute_em_apps_installed')

    @api.depends_context('uid')
    def _compute_em_apps_installed(self):
        apps = [app for _key, _module, app in INTEGRATIONS]
        installed = set(self.env['ir.module.module'].sudo().search(
            [('name', 'in', apps), ('state', '=', 'installed')]).mapped('name'))
        for settings in self:
            for key, _module, app in INTEGRATIONS:
                settings[f'em_{key}_installed'] = app in installed
            settings.em_any_app_installed = bool(installed)
