# Part of Cliff's Country Crafts. See LICENSE file for full copyright and licensing details.

"""Dotted field paths, e.g. ``contractor_company_id.user_id``: a field on the
trigger record, or on a record it links to."""

from odoo import models


def path_fields(env, model_name, path):
    """The fields along ``path`` from ``model_name``, or [] when it isn't valid."""
    result, model = [], model_name
    for name in (path or '').split('.'):
        field = env[model]._fields.get(name) if model in env else None
        if field is None:
            return []
        result.append(field)
        model = field.comodel_name if field.relational else None
    return result


def path_label(env, model_name, path):
    """``path`` as people read it: "Contractor Company › Responsible"."""
    return ' › '.join(
        env[field.model_name].fields_get([field.name], ['string']).get(field.name, {}).get('string')
        or field.string
        for field in path_fields(env, model_name, path)
    )


def follow_path(record, path):
    """The value at the end of ``path``: every linked record for a relational
    field, the first record's value for the others."""
    value = record
    for name in path.split('.'):
        value = value.mapped(name) if value._fields[name].relational else value[:1][name]
    return value


def sync_paths(env, vals, field_names):
    """Fill in the path when only the former single-field Many2one is given.

    ``field_names`` is {former Many2one: path field}. Code and data written
    before paths existed keep working this way.
    """
    for old, path in field_names.items():
        if old in vals and path not in vals:
            vals = dict(vals, **{path: env['ir.model.fields'].sudo().browse(vals[old] or []).name})
    return vals


def users_at(record, path):
    """The users at the end of ``path`` (none when it doesn't lead to users)."""
    users = record.env['res.users']
    value = follow_path(record, path) if record and path else users
    return value if isinstance(value, models.BaseModel) and value._name == users._name else users
