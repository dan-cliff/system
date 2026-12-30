{
    'name': "Events - Rostering",
    'version': '19.0.1.0.0',
    'category': 'Marketing/Events',
    'summary': "Staff events from Rostering",
    'description': """
        Switched on in Settings > Events > Integrations.

        - Create or pick the duties of an event.
        - Add the shifts needed to cover it: they go on the roster of that period
          as open shifts, or for the people picked. A draft roster is made when
          there is none.
        - The event lists its shifts and how many still need somebody. Shifts get
          an Event field, list column, search field and group-by.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['event_management', 'advanced_rostering'],
    'data': [
        'security/ir.model.access.csv',
        'views/em_event_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
