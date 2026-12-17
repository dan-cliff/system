{
    'name': 'Contractor Management - Actions',
    'version': '19.0.1.0.0',
    'category': 'Services/Contractors',
    'summary': 'Contractor Companies on Actions, and contractor actions in the Actions app',
    'description': """
        Switched on in Settings > Contractor Management > Integrations.

        - Actions get a Contractor Company field in their Organisation section
          (and as a list column, search field and group-by).
        - Contractor Companies get an Actions button: actions raised from them
          are stored in Actions (one table for every app's actions).
        - Contractors > Actions opens Actions filtered to contractor actions
          (remove the filter to see every action).
        - Contractor Management users work on the actions of the companies
          they can see, following their Contractor Companies permissions.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['contractor_management', 'advanced_actions'],
    'data': [
        'security/ir.model.access.csv',
        'security/advanced_actions_contractor_security.xml',
        'views/advanced_action_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
