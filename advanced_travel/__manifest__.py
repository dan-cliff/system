{
    'name': 'Travel',
    'version': '19.0.1.1.0',
    'category': 'Human Resources/Travel',
    'sequence': 72,
    'summary': 'Travel requests for flights, hotels and cars, approved by rules you can edit, and a booking desk',
    'description': """
Travel (advanced_travel)
========================
* Trips: who is travelling, why, where, when, and the flights, hotels and cars
  they need with their estimated cost. Staff request for themselves or others.
* Workflow: Draft -> Awaiting Approval -> Approved (or Refused, with a reason,
  or Cancelled). Changing an approved trip sends it through the rules again.
* Approval Rules (Configuration): each has conditions (cost, domestic or
  international, flight / hotel / car, cabin upgrades, travellers, destination,
  travel dates) and an outcome (no approval, the traveller's 1st to 4th Up
  Manager, named people, not allowed). The strictest matching rule wins.
  Exceptions are limited to dates and override the other rules, e.g. flights to
  the Christmas party without approval.
* Nobody approves a trip they requested or travel on (Settings can let the
  Travel Administrator).
* Involvement based access: travellers, the requester, the approvers and people
  added to a trip can open it, on top of the usual permissions.
* Portal: subcontractors and volunteers with a portal login linked to their
  employee request trips and follow them on the portal.
* Permissions per CLAUDE.md; roles ship in advanced_travel_permission.
""",
    'author': "Cliff's Country Crafts",
    'license': 'LGPL-3',
    'depends': ['advanced_hr', 'hr_homeworking', 'mail', 'base_setup', 'portal'],
    'data': [
        'security/advanced_travel_security.xml',
        'security/ir.model.access.csv',
        'data/res_lang_data.xml',
        'data/travel_data.xml',
        'data/travel_rule_data.xml',
        'data/travel_cron_data.xml',
        'wizard/travel_refuse_wizard_views.xml',
        'views/travel_option_views.xml',
        'views/travel_rule_views.xml',
        'views/travel_booking_views.xml',
        'views/travel_trip_views.xml',
        'views/res_config_settings_views.xml',
        'views/portal_templates.xml',
        'views/menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'advanced_travel/static/src/**/*',
        ],
    },
    'application': True,
    'installable': True,
}
