{
    'name': 'Social Manager - Actions',
    'version': '19.0.1.0.0',
    'category': 'Marketing/Social Manager',
    'summary': 'Raise Actions from social posts, and from the action items of AI proposals',
    'description': """
        Installs automatically when both Social Manager and Actions are installed.

        - Raise Actions from a post (Actions smart button)
        - Progressing an AI proposal turns its action items (photos to take, links
          to prepare, ...) into Actions assigned to whoever progressed it, due on
          the suggested posting date
        - Social Manager › Actions opens Actions filtered to Social Manager (remove
          the filter to see every action)
        - A post's actions follow the post's permissions
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['social_manager', 'advanced_actions'],
    'data': [
        'security/ir.model.access.csv',
        'security/advanced_actions_social_manager_security.xml',
        'views/advanced_action_views.xml',
        'views/social_post_views.xml',
    ],
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
