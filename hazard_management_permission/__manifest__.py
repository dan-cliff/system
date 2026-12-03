# -*- coding: utf-8 -*-
{
    'name': 'Hazards - Permission Management',
    'version': '19.0.1.0.0',
    'category': 'Human Resources/Health & Safety',
    'summary': 'Standard Permission Management roles for Hazards',
    'description': """
        Installs automatically when both Hazards and Permission Management are
        installed, and adds these roles:

        - Hazards – Administrator: everything, including deleting any hazard,
          closing hazards, and Configuration
        - Hazards – Safety Officer: create, view and edit every hazard, and
          close, cancel and reopen them
        - Hazards – Manager: create and edit their own and their team's hazards
        - Hazards – Employee: report hazards and edit their own
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['hazard_management', 'permission_management'],
    'data': [
        'data/permission_role_data.xml',
    ],
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
