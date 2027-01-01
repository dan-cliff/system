{
    'name': "Events - On Site",
    'version': '19.0.1.0.0',
    'category': 'Marketing/Events',
    'summary': "Sign in to events at an On Site kiosk",
    'description': """
        Switched on in Settings > Events > Integrations.

        - Create an On Site Location with a kiosk for an event, or pick one.
        - Attendees and vendors scan the QR code of their ticket at the kiosk to
          sign in to the event. Employees sign in there as usual.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['event_management', 'advanced_attendance'],
    'data': [
        'views/em_event_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
