{
    'name': "Contractor Management - Sign'r",
    'version': '19.0.1.0.0',
    'category': 'Services/Contractors',
    'summary': "Contractor Companies on Sign'r records",
    'description': """
        Switched on in Settings > Contractor Management > Integrations.

        - Sign'r sign requests get a Contractor Company field in their
          Organisation section (and as a list column, search field and
          group-by).
        - Contractor Companies get a button listing their sign requests.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['contractor_management', 'signr'],
    'data': [
        'views/contractor_company_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
