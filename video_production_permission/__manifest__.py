{
    'name': 'Video Production - Permission Management',
    'version': '19.0.1.0.0',
    'category': 'Marketing/Video Production',
    'summary': 'Permission Management role for Video Production bulk updates',
    'description': """
Installs automatically when both Video Production and Permission Management are
installed, and adds the role:

- Video Production – Bulk Updater: change several ideas, productions, shoots,
  edit jobs, reviews or metadata records at once
""",
    'author': "Cliff's Country Crafts",
    'depends': ['video_production', 'permission_management'],
    'data': [
        'data/permission_role_data.xml',
    ],
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
