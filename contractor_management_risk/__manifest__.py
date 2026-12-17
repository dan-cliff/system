{
    'name': 'Contractor Management - Risk Management',
    'version': '19.0.1.0.0',
    'category': 'Services/Contractors',
    'summary': 'Contractor Companies on Risk Management records',
    'description': """
        Switched on in Settings > Contractor Management > Integrations.

        - Risk Management risk assessments get a Contractor Company field in their
          Organisation section (and as a list column, search field and
          group-by).
        - Contractor Companies get a button listing their risk assessments.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['contractor_management', 'risk_management'],
    'data': [
        'views/contractor_company_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
