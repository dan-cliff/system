{
    'name': 'Shop the Video - Permission Management',
    'version': '19.0.1.0.0',
    'category': 'Marketing/Video Production',
    'summary': 'Standard Permission Management roles for Shop the Video',
    'description': """
        Installs automatically when both Shop the Video and Permission
        Management are installed, and adds these roles:

        - Shop the Video – Administrator: everything, including deleting any
          video, creating discount codes and Configuration
        - Shop the Video – Manager: create and edit their own and their team's
          videos
        - Shop the Video – Employee: create and edit their own videos
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['video_commerce', 'permission_management'],
    'data': [
        'data/permission_role_data.xml',
    ],
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
