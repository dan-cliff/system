{
    'name': 'Contractor Management - Checklists',
    'version': '19.0.1.0.0',
    'category': 'Services/Contractors',
    'summary': 'Contractor Companies on Checklists records',
    'description': """
        Switched on in Settings > Contractor Management > Integrations.

        - Checklists checklists get a Contractor Company field in their
          Organisation section (and as a list column, search field and
          group-by).
        - Contractor Companies get a button listing their checklists.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['contractor_management', 'checklists'],
    'data': [
        'views/contractor_company_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
