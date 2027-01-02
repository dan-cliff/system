{
    'name': 'Remap Events Contacts to Advanced Accounts',
    'version': '19.0.1.0.0',
    'category': 'Marketing/Events',
    'summary': 'Event registrations pick an Account and Contact',
    'description': """
        Switched on in Settings > Advanced Accounts. Event registrations pick an
        Account and a Contact (only that Account's Contacts) in place of the
        Customer, which keeps following them. Registrations from the website
        join Advanced Accounts when they are confirmed.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['advanced_accounts', 'event_management'],
    'data': [
        'views/em_registration_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
