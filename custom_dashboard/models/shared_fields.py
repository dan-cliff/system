"""Fields that mean the same thing on many models.

A slicer on one of these fields filters every widget whose model has the
field too, whatever that model is. CLAUDE.md ("Shared fields") gives the one
name each of them must have on new models: the first name listed here. The
other names are older ones still in use, recognised so existing models can be
filtered too. Keep both lists in step when a shared field is added.
"""

SHARED_FIELDS = {
    'company': {
        'label': 'Company',
        'names': ('company_id',),
        'comodels': ('res.company',),
    },
    'division': {
        'label': 'Division',
        'names': ('org_division_id', 'division_id'),
        'comodels': ('org.division',),
    },
    'business_unit': {
        'label': 'Business Unit',
        'names': ('org_business_unit_id', 'business_unit_id'),
        'comodels': ('org.business.unit',),
    },
    'location': {
        'label': 'Location',
        'names': ('org_location_id', 'location_id'),
        'comodels': ('org.location',),
    },
    'department': {
        'label': 'Department',
        'names': ('org_department_id', 'department_id'),
        'comodels': ('org.department', 'hr.department'),
    },
    'responsible_person': {
        'label': 'Responsible Person',
        'names': ('responsible_person_id', 'responsible_id', 'responsible_user_id',
                  'responsible_manager_id', 'user_id'),
        'comodels': ('res.users', 'hr.employee'),
    },
}


def shared_field_key(field):
    """The key in SHARED_FIELDS that ORM ``field`` stands for, or None."""
    if field is None or field.type != 'many2one':
        return None
    for key, spec in SHARED_FIELDS.items():
        if field.name not in spec['names'] or field.comodel_name not in spec['comodels']:
            continue
        # "user_id" holds all kinds of users (salesperson, attendee, ...), so
        # it only counts where it is labelled as the person responsible.
        if field.name == 'user_id' and not (field.string or '').startswith('Responsible'):
            continue
        return key
    return None


def shared_field_name(Model, key, comodel_name):
    """Name of ``Model``'s field for shared field ``key``, or None.

    The field must link to ``comodel_name``: ids of an Employees department
    mean nothing on a field linking to an Organisation department.
    """
    for name in SHARED_FIELDS[key]['names']:
        field = Model._fields.get(name)
        if (
            field is not None
            and field.type == 'many2one'
            and field.comodel_name == comodel_name
            and field._description_searchable
            and shared_field_key(field) == key
        ):
            return name
    return None
