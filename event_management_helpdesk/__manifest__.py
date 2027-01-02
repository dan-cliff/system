{
    'name': "Events - Helpdesk",
    'version': '19.0.1.0.0',
    'category': 'Marketing/Events',
    'summary': "A help desk for each event",
    'description': """
        Switched on in Settings > Events > Integrations.

        - Give an event its own Help Desk Team, or pick one. Its web form and
          email address fill in the event's Help Page and Help Email, which are in
          the event's emails and on its website page.
        - The event lists the team's tickets.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['event_management', 'helpdesk_management'],
    'data': [
        'security/ir.model.access.csv',
        'views/em_event_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
