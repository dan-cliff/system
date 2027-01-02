{
    'name': 'Remap Vineyard Contacts to Advanced Accounts',
    'version': '19.0.1.0.0',
    'category': 'Agriculture',
    'summary': 'Plantings pick their Nursery from Accounts',
    'description': """
        Switched on in Settings > Advanced Accounts. Plantings pick the Nursery
        that supplied the vines from Accounts. The partner field is kept in step.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['advanced_accounts', 'vineyard_management'],
    'data': [
        'views/vineyard_planting_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
