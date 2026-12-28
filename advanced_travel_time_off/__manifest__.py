{
    'name': 'Travel - Time Off',
    'version': '19.0.1.0.0',
    'category': 'Human Resources/Travel',
    'summary': 'Show Travelling for Work next to Time Off',
    'description': """
        Installs automatically when Travel and Odoo's Time Off are both
        installed, so a worker's usual working location does not hide that they
        are travelling. Time off still comes first.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['advanced_travel', 'hr_holidays_homeworking'],
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
