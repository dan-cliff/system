{
    'name': 'Company Removal - Permission Management',
    'version': '19.0.1.0.0',
    'category': 'Administration',
    'summary': 'Standard Permission Management roles for Company Removal',
    'description': """
Installs automatically when both Company Removal and Permission Management are
installed, and adds these roles:

- Company Removal – Administrator: archive, restore and permanently delete
  companies
- Company Removal – Archiver: archive and restore companies; no deleting

There are no Manager or Employee roles: removing a company is only for
administrators.
""",
    'author': "Cliff's Country Crafts",
    'depends': ['company_removal', 'permission_management'],
    'data': ['data/permission_role_data.xml'],
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
