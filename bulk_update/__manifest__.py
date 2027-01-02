{
    'name': 'Bulk Update',
    'version': '19.0.1.1.0',
    'category': 'Productivity',
    'summary': 'Change fields on many records at once, from every list',
    'description': """
Bulk Update
===========
Tick records in any list and press "Bulk Update" to change one or more fields on
all of them: set a value, clear it, or add, remove or replace tags.

* Only for users with the "Bulk Update" permission, and administrators.
* Works for every app. The fields offered are those the user can edit on the
  model's form.
* Nobody can change more than they can on the form: access rights apply, and a
  field that is locked or hidden for a record (a confirmed order, for instance)
  is left alone there. Records that were left alone are listed afterwards.
* All or nothing: when one record can't be saved, none of them changes.

For developers, on a model (no dependency on this module needed):

* _bulk_update_fields = ['a', 'b']: offer exactly these fields
* _bulk_update_exclude = ['a']: leave these out of the usual fields
* _bulk_update = False: no Bulk Update, e.g. when the model has a wizard of its own
""",
    'author': "Cliff's Country Crafts",
    'depends': ['web'],
    'data': [
        'security/bulk_update_security.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'bulk_update/static/src/*',
        ],
    },
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
