{
    'name': 'Bulk Update - Organisation Structure',
    'version': '19.0.1.0.0',
    'category': 'Hidden/Tools',
    'summary': 'The Organisation fields in every Bulk Update dialog',
    'description': """
Installs automatically when both Bulk Update and Organisation Structure are
installed. The Bulk Update dialog of every model with the Organisation fields
gets an Organisation section: Division, Business Unit, Location and Department,
as configured in Settings > Organisational Management.
""",
    'author': "Cliff's Country Crafts",
    'license': 'LGPL-3',
    'depends': ['bulk_update', 'org_structure'],
    'auto_install': True,
    'installable': True,
}
