{
    'name': 'Bulk Update',
    'version': '19.0.1.0.0',
    'category': 'Hidden/Tools',
    'summary': 'The base of the Bulk Update dialogs: change several fields on the selected records at once',
    'description': """
Technical module: gives other apps the ``bulk.update.mixin``, from which each
app makes a Bulk Update dialog per model (see CLAUDE.md > Bulk updates).

The user ticks the fields to change; only those are written. Tags and other
many2many fields can be added to, removed from or replaced. With Organisation
Structure installed, every dialog also gets the Organisation fields of its
model (``bulk_update_org``).
""",
    'author': "Cliff's Country Crafts",
    'license': 'LGPL-3',
    'depends': ['web'],
    'installable': True,
}
