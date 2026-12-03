{
    'name': 'Hazards - Actions',
    'version': '19.0.1.0.1',
    'category': 'Human Resources/Health & Safety',
    'summary': "Keep Hazards' actions in the Actions app, linked to their hazard",
    'description': """
        Installs automatically when both Hazards and Actions are installed.

        - Every action raised for a hazard (by hand, or from an AI Hazard
          Analysis) is an Action in the Actions app, linked back to its hazard,
          with its Hierarchy of Controls type: assigned users, Due At, status,
          Required Checklist and chatter come from Actions
        - Hazards' own actions are moved into Actions on install, with their
          chatter, and moved back if this module is uninstalled
        - Hazards › Actions opens Actions filtered to Hazards (remove the filter
          to see every action); hazards show their actions in a tab and a
          stat button
        - Access follows the hazard: each Hazards permission opens the actions
          of the hazards it opens
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['hazard_management', 'advanced_actions'],
    'data': [
        'security/ir.model.access.csv',
        'security/advanced_actions_hazard_security.xml',
        'views/advanced_action_views.xml',
        'views/hazard_report_views.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'uninstall_hook': 'uninstall_hook',
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
