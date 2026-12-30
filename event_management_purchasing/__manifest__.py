{
    'name': "Events - Purchasing",
    'version': '19.0.1.0.0',
    'category': 'Marketing/Events',
    'summary': "Purchases for events",
    'description': """
        Switched on in Settings > Events > Integrations.

        - Create purchases from an event; the event lists them with their total.
        - Purchase orders get an Event field, list column, search field and
          group-by.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['event_management', 'advanced_purchasing'],
    'data': [
        'views/em_event_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
