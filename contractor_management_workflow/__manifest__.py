{
    'name': 'Contractor Management - Workflow Engine',
    'version': '19.0.1.0.0',
    'category': 'Services/Contractors',
    'summary': 'Contractor Companies on Workflow Engine records',
    'description': """
        Switched on in Settings > Contractor Management > Integrations.

        - Workflow Engine automations get a Contractor Company field in their
          Organisation section (and as a list column, search field and
          group-by).
        - Contractor Companies get a button listing their automations.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['contractor_management', 'workflow_automation'],
    'data': [
        'views/contractor_company_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
