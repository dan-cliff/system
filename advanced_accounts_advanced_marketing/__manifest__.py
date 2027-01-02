{
    'name': 'Remap Marketing Manager Contacts to Advanced Accounts',
    'version': '19.0.1.0.0',
    'category': 'Marketing/Marketing Manager',
    'summary': 'Marketing contacts are linked to Accounts and Contacts',
    'description': """
        Switched on in Settings > Advanced Accounts. A marketing contact can be
        linked to an Account and Contact: picking a Contact fills in the name, email
        and phone, and changes made on the Contact later are taken over. Contacts can
        be added to mailing lists straight from Advanced Accounts.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['advanced_accounts', 'advanced_marketing'],
    'data': [
        'views/marketing_contact_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
