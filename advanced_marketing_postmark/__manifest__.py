{
    'name': 'Marketing Manager - Postmark',
    'version': '19.0.1.0.0',
    'category': 'Marketing/Marketing Manager',
    'summary': 'Sends marketing emails through a Postmark broadcast stream',
    'description': """
Installs automatically when both Marketing Manager and Postmark Email are
installed. Postmark wants bulk email kept apart from invoices, password resets
and other transactional email: choose a broadcast stream for marketing emails in
Settings > Marketing Manager, and every other email keeps its own stream.
""",
    'author': "Cliff's Country Crafts",
    'license': 'LGPL-3',
    'depends': ['advanced_marketing', 'postmark_email'],
    'data': ['views/res_config_settings_views.xml'],
    'auto_install': True,
    'installable': True,
}
