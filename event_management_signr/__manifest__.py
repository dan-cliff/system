{
    'name': "Events - Sign'r",
    'version': '19.0.1.0.0',
    'category': 'Marketing/Events',
    'summary': "Send Sign'r requests to vendors and attendees",
    'description': """
        Switched on in Settings > Events > Integrations.

        - Request a signature from a registration, and see its sign requests.
        - Send one template to all vendors or attendees of an event, or to the
          registrations picked in the list.
        Templates for this are made in Sign'r for the "Event Registration" model.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['event_management', 'signr'],
    'data': [
        'security/ir.model.access.csv',
        'views/em_event_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
