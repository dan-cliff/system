{
    'name': 'Events - Permission Management',
    'version': '19.0.1.0.0',
    'category': 'Marketing/Events',
    'summary': 'Standard Permission Management roles for Events',
    'description': """
        Installs automatically when both Events and Permission Management are
        installed, and adds these roles:

        - Events – Administrator: everything, including deleting and Configuration
        - Events – Manager: create and edit their own and their team's events and
          registrations
        - Events – Employee: create and edit their own events and registrations
        - Events – Registrations Officer: view every event, work on every
          registration, confirm or decline vendors and check people in
        - Events – Door Staff: view events and registrations, and check people in
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['event_management', 'permission_management'],
    'data': [
        'data/permission_role_data.xml',
    ],
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
