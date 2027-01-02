{
    'name': "Events - Point of Sale",
    'version': '19.0.1.0.0',
    'category': 'Marketing/Events',
    'summary': "Link Point of Sale sessions to events",
    'description': """
        Switched on in Settings > Events > Integrations.

        - Pick the event when opening a register. It can also be set or changed on
          the session afterwards.
        - The event lists its sessions with what they sold.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['event_management', 'point_of_sale'],
    'data': [
        'views/em_event_views.xml',
    ],
    'assets': {
        'point_of_sale._assets_pos': [
            'event_management_pos/static/src/**/*',
        ],
    },
    'installable': True,
    'license': 'LGPL-3',
}
