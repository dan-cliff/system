{
    'name': 'Marketing Manager - Permission Management',
    'version': '19.0.1.0.0',
    'category': 'Marketing/Marketing Manager',
    'summary': 'Standard Permission Management roles for Marketing Manager',
    'description': """
Installs automatically when both Marketing Manager and Permission Management are
installed, and adds these roles:

- Marketing Manager – Administrator: everything, including Configuration
- Marketing Manager – Manager: create and edit their own and their team's records
- Marketing Manager – Employee: create and edit their own records
- Marketing Manager – Sender: send mailings and launch automations
""",
    'author': "Cliff's Country Crafts",
    'license': 'LGPL-3',
    'depends': ['advanced_marketing', 'permission_management'],
    'data': ['data/permission_role_data.xml'],
    'auto_install': True,
    'installable': True,
}
