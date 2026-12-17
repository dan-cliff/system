{
    'name': 'Contractor Management - Dangerous Goods',
    'version': '19.0.1.0.0',
    'category': 'Services/Contractors',
    'summary': 'Contractor Companies on Dangerous Goods records',
    'description': """
        Switched on in Settings > Contractor Management > Integrations.

        - Dangerous Goods chemicals, asbestos items get a Contractor Company field in their
          Organisation section (and as a list column, search field and
          group-by).
        - Contractor Companies get a button listing their chemicals, asbestos items.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['contractor_management', 'dangerous_goods'],
    'data': [
        'views/contractor_company_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
