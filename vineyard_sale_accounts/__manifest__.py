{
    'name': 'Vineyard - Sales with Advanced Accounts',
    'version': '19.0.1.0.0',
    'category': 'Agriculture',
    'summary': 'Mark Accounts as wine resellers',
    'description': """
        Installs automatically when Vineyard - Sales and Advanced Accounts are
        installed. Accounts get the Wine Reseller switch and Liquor Licence
        Number, the same ones their contact has.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['vineyard_sale', 'advanced_accounts'],
    'data': [
        'views/advanced_account_views.xml',
    ],
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
