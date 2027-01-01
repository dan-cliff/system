{
    'name': 'Events',
    'version': '19.0.1.0.0',
    'category': 'Marketing/Events',
    'summary': 'Plan events, sell tickets and stalls online, and check people in',
    'description': """
Events (event_management)
=========================
* Events on a calendar: popup markets, conferences, hosted weekends and other
  special events, with a venue, a Responsible and a page on the website.
  Events can repeat (daily, weekly, monthly, yearly): each date is an event of
  its own, and changes can be copied to the following dates.
* Event Types (Configuration) decide which sections an event has:

  - Attendee Registration: people register at /events, for free or with
    tickets paid in the online shop.
  - Vendor Registration: vendors book a stall. Each event chooses whether they
    pay in the online shop, or ask for a stall that we confirm and invoice
    separately.
  - Accommodation: attendees and vendors can add a place to stay.

* Every registration has tickets with a QR code, sent by email and on the
  customer's portal. Unpaid carts hold their places for a while (Settings).

Integrations (Settings > Events > Integrations): each app switched on installs
a small integration module, event_management_<app>. Only installed apps are
offered.

Permissions per CLAUDE.md: per-model privileges on Events and Registrations,
the Confirm Registrations and Check In workflow privileges and the Events
Administrator; standard roles ship in event_management_permission.
""",
    'author': "Cliff's Country Crafts",
    'license': 'LGPL-3',
    'depends': ['base_setup', 'mail', 'portal', 'hr', 'website_sale'],
    'data': [
        'security/event_management_security.xml',
        'security/ir.model.access.csv',
        'data/res_lang_data.xml',
        'data/event_management_data.xml',
        'data/mail_template_data.xml',
        'views/em_event_views.xml',
        'views/em_registration_views.xml',
        'views/em_config_views.xml',
        'views/res_config_settings_views.xml',
        'views/menus.xml',
        'views/website_templates.xml',
        'views/portal_templates.xml',
    ],
    'installable': True,
    'application': True,
}
