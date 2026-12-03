# -*- coding: utf-8 -*-
{
    'name': 'AI Hazard Analysis - Permission Management',
    'version': '19.0.1.0.0',
    'category': 'Human Resources/Health & Safety',
    'summary': 'Standard Permission Management roles for AI Hazard Analysis',
    'description': """
        Installs automatically when both AI Hazard Analysis and Permission
        Management are installed, and adds these roles:

        - AI Hazard Analysis – Administrator: everything, including deleting any
          photo analysis, and its settings
        - AI Hazard Analysis – Manager: create and edit their own and their
          team's photo analyses
        - AI Hazard Analysis – Employee: create and edit their own photo
          analyses

        Raising hazard reports from an analysis also needs a Hazards role.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['hazard_ai_analysis', 'permission_management'],
    'data': [
        'data/permission_role_data.xml',
    ],
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
