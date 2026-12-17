{
    'name': 'Contractor Management - On Site',
    'version': '19.0.1.0.0',
    'category': 'Services/Contractors',
    'summary': 'Contractor Companies on On Site records',
    'description': """
        Switched on in Settings > Contractor Management > Integrations.

        - On Site attendances get a Contractor Company field in their
          Organisation section (and as a list column, search field and
          group-by).
        - Contractor Companies get a button listing their attendances.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['contractor_management', 'advanced_attendance'],
    'data': [
        'views/contractor_company_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
