{
    'name': "Events - Timesheets",
    'version': '19.0.1.0.0',
    'category': 'Marketing/Events',
    'summary': "Hours worked on events",
    'description': """
        Switched on in Settings > Events > Integrations.

        - Create or pick the Work Types people book their time for an event on.
        - The event shows the hours worked by everyone together. A Work Type used
          by one event counts in full; one shared by several events counts on each
          event's own days.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['event_management', 'advanced_timesheet'],
    'data': [
        'security/ir.model.access.csv',
        'views/em_event_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
