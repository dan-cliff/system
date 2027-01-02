{
    'name': 'Travel - Permission Management',
    'version': '19.0.1.1.0',
    'category': 'Human Resources/Travel',
    'summary': 'Standard Permission Management roles for Travel',
    'description': """
        Installs automatically when both Travel and Permission Management are
        installed, and adds these roles:

        - Travel – Administrator: everything, including the Approval Rules
        - Travel – Manager: request and edit trips for themselves and their team,
          and approve the ones the rules send them; no deleting
        - Travel – Employee: request and edit their own trips
        - Travel – Approver: approve or refuse any trip
        - Travel – Booking Desk: book approved trips and attach their tickets
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['advanced_travel', 'permission_management'],
    'data': [
        'data/permission_role_data.xml',
    ],
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
