{
    'name': 'Vineyard - Permission Management',
    'version': '19.0.1.0.0',
    'category': 'Agriculture',
    'summary': 'Standard Permission Management roles for Vineyard',
    'description': """
        Installs automatically when both Vineyard and Permission Management are
        installed, and adds these roles:

        - Vineyard – Administrator: everything, including deleting any record,
          completing harvests, and Configuration
        - Vineyard – Harvest Manager: every harvest, and completing them
        - Vineyard – Manager: create and edit their own and their team's records
        - Vineyard – Employee: create and edit their own records

        Every role can see all vineyards and blocks, as every other record is
        about one of them.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['vineyard_management', 'permission_management'],
    'data': [
        'data/permission_role_data.xml',
    ],
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
