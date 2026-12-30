{
    'name': 'Social Manager - Permission Management',
    'version': '19.0.1.0.0',
    'category': 'Marketing/Social Manager',
    'summary': 'Standard Permission Management roles for Social Manager',
    'description': """
        Installs automatically when both Social Manager and Permission Management
        are installed, and adds these roles:

        - Social Manager – Administrator: everything, including Configuration
        - Social Manager – Manager: create and edit their own and their team's
          records; no deleting
        - Social Manager – Employee: create and edit their own records, and submit
          posts for approval; no deleting
        - Social Manager – Publisher: publish and schedule posts
        - Social Manager – Approver: approve or reject submitted posts
        - Social Manager – Moderator: reply to, hide and delete comments

        The roles for one Platform or Page / Channel ("Social Manager: Facebook -
        Approve Posts", ...) are created by Social Manager itself.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['social_manager', 'permission_management'],
    'data': [
        'data/permission_role_data.xml',
    ],
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
