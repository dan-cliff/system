{
    'name': 'Remap Social Manager Contacts to Advanced Accounts',
    'version': '19.0.1.0.0',
    'category': 'Marketing/Social Manager',
    'summary': 'Social media platforms pick the Account and Contact who pay their income',
    'description': """
        Switched on in Settings > Advanced Accounts. Social Manager platforms pick
        the Account and Contact (only that Account's Contacts) who pay their
        monetisation income in place of the Paying Partner, which follows them, so
        monetisation invoices are addressed as before.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['advanced_accounts', 'social_manager'],
    'data': [
        'views/social_platform_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
