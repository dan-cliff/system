{
    'name': 'Contractor Management - Video Production',
    'version': '19.0.1.1.0',
    'category': 'Services/Contractors',
    'summary': 'Contractor Companies on Video Production records',
    'description': """
        Switched on in Settings > Contractor Management > Integrations.

        - Video Production productions get a Contractor Company field in their
          Organisation section (and as a list column, in Bulk Update, search field and
          group-by).
        - Contractor Companies get a button listing their productions.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['contractor_management', 'video_production'],
    'data': [
        'views/contractor_company_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
