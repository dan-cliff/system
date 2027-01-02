{
    'name': 'Vineyard Winemaking - Permission Management',
    'version': '19.0.1.0.0',
    'category': 'Agriculture',
    'summary': 'Standard Permission Management roles for Winemaking',
    'description': """
        Installs automatically when both Vineyard - Winemaking and Permission
        Management are installed, and adds these roles:

        - Winemaking – Administrator: every wine, recipe and batch, including
          deleting them, and making and bottling
        - Winemaking – Winemaker: create and edit every wine, recipe and batch,
          and make and bottle wine
        - Winemaking – Manager: create and edit their own and their team's
        - Winemaking – Employee: create and edit their own

        Every role can see all harvests, wines, recipes and batches, to choose
        what a wine is made from. Configuration needs Vineyard – Administrator.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['vineyard_winemaking', 'permission_management'],
    'data': [
        'data/permission_role_data.xml',
    ],
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
