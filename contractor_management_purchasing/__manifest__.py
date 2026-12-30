{
    'name': 'Contractor Management - Purchasing',
    'version': '19.0.1.0.0',
    'category': 'Services/Contractors',
    'summary': 'Contractor Companies on Purchasing records',
    'description': """
        Switched on in Settings > Contractor Management > Integrations.

        - Purchasing purchases get a Contractor Company field in their
          Organisation section (and as a list column, search field and
          group-by) filled in from the vendor.
        - Contractor Companies get a button listing their purchases.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['contractor_management', 'advanced_purchasing'],
    'data': [
        'views/contractor_company_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
