{
    'name': "Events - Travel",
    'version': '19.0.1.0.0',
    'category': 'Marketing/Events',
    'summary': "Travel requests for events",
    'description': """
        Switched on in Settings > Events > Integrations.

        - Raise a travel request from an event, filled in with its dates and place.
        - The event lists its trips and their bookings.
        - Trips get an Event field, list column, search field and group-by.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['event_management', 'advanced_travel'],
    'data': [
        'views/em_event_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
