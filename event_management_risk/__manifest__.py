{
    'name': "Events - Risk Management",
    'version': '19.0.1.0.0',
    'category': 'Marketing/Events',
    'summary': "Risk assessments for events",
    'description': """
        Switched on in Settings > Events > Integrations.

        - Create a risk assessment from an event; the event lists its assessments.
        - Risk assessments get an Event field, list column, search field and
          group-by.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['event_management', 'risk_management'],
    'data': [
        'views/em_event_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
