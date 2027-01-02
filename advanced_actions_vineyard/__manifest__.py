{
    'name': 'Vineyard - Actions',
    'version': '19.0.1.0.0',
    'category': 'Agriculture',
    'summary': 'Follow up inspections and observations in the Actions app',
    'description': """
        Installs automatically when both Vineyard and Actions are installed.

        - Inspections and observations get an Actions tab and stat button:
          actions raised there are stored in Actions, linked back to them
        - Vineyard › Field Work › Actions opens Actions filtered to Vineyard
          (remove the filter to see every action)
        - Access follows the inspection or observation: each permission on it
          opens its actions
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['vineyard_management', 'advanced_actions'],
    'data': [
        'security/ir.model.access.csv',
        'security/advanced_actions_vineyard_security.xml',
        'views/advanced_action_views.xml',
        'views/vineyard_views.xml',
    ],
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
