from lxml import etree

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

YES_NO = [('yes', 'Yes'), ('no', 'No')]
# Technical modes, not user options.
MANY2MANY_MODES = [('none', 'Keep'), ('add', 'Add'), ('remove', 'Remove'), ('replace', 'Replace All With')]


class BulkUpdateMixin(models.AbstractModel):
    """Change several fields on the selected records at once.

    A model's dialog is a TransientModel that inherits this mixin and has:

    * ``_bulk_model``: the model it updates;
    * ``_bulk_group``: the group that may use it (the app's Bulk Update permission);
    * the fields to update, under the names they have on that model, each with
      an ``update_<name>`` Boolean (its tick box), or a ``mode_<name>``
      Selection of ``MANY2MANY_MODES`` for a many2many;
    * ``_bulk_layout()``: the sections of the form and the fields in them.

    A Boolean of the model is a Selection of ``YES_NO`` here, and a Selection
    takes its options with ``selection=lambda self: self._bulk_selection('<name>')``.
    The form is built from the layout, so the dialog needs no view.

    Only ticked fields are written; a ticked field left empty is cleared, unless
    it is required on the model or listed in ``_bulk_required``. Records are
    written with the user's own rights.
    """
    _name = 'bulk.update.mixin'
    _description = 'Bulk Update'

    _bulk_model = None
    _bulk_group = None
    _bulk_required = ()

    bulk_record_ids = fields.Json(default=lambda self: self._default_bulk_record_ids())
    bulk_record_count = fields.Integer(
        string='Selected Records', readonly=True, default=lambda self: len(self._default_bulk_record_ids()))

    @api.model
    def _default_bulk_record_ids(self):
        if self.env.context.get('active_model') not in (None, self._bulk_model):
            return []
        return self.env.context.get('active_ids') or []

    @api.model
    def _bulk_selection(self, name):
        return self.env[self._bulk_model]._fields[name]._description_selection(self.env)

    # ------------------------------------------------------------------
    # Form
    # ------------------------------------------------------------------
    @api.model
    def _bulk_layout(self):
        """[(section title, [field names])]"""
        return []

    @api.model
    def _bulk_field_attributes(self, name):
        """Extra view attributes of a field. ``groups`` also hides its label and tick box."""
        field = self._fields[name]
        attributes = {}
        if field.type in ('date', 'datetime'):
            attributes['options'] = "{'numeric': True}"
        elif field.type == 'many2one':
            attributes['options'] = "{'no_create': True}"
            if field.comodel_name == 'res.users':
                attributes['widget'] = 'many2one_avatar_user'
        elif field.type == 'many2many':
            color = 'color' in self.env[field.comodel_name]._fields and field.comodel_name != 'res.company'
            attributes['widget'] = 'many2many_tags'
            attributes['options'] = (
                "{'no_create': True, 'color_field': 'color'}" if color else "{'no_create': True}")
        return attributes

    @api.model
    def _bulk_is_required(self, name):
        field = self.env[self._bulk_model]._fields[name]
        return bool(field.required) or field.type == 'boolean' or name in self._bulk_required

    @api.model
    def _bulk_add_field(self, parent, name):
        attributes = self._bulk_field_attributes(name)
        common = {'groups': attributes.pop('groups')} if 'groups' in attributes else {}
        etree.SubElement(parent, 'label', {'for': name, **common})
        row = etree.SubElement(parent, 'div', {'class': 'd-flex gap-2 align-items-center', **common})
        if self._fields[name].type == 'many2many':
            etree.SubElement(row, 'field', {'name': f'mode_{name}', 'nolabel': '1', 'class': 'w-auto'})
            hidden = {'invisible': f"mode_{name} == 'none'"}
        else:
            etree.SubElement(row, 'field', {'name': f'update_{name}', 'nolabel': '1', 'class': 'w-auto'})
            hidden = {'readonly': f'not update_{name}'}
            if self._bulk_is_required(name):
                hidden['required'] = f'update_{name}'
        etree.SubElement(row, 'field', {'name': name, 'nolabel': '1', **hidden, **attributes})

    @api.model
    def _bulk_form_sections(self, container):
        for title, names in self._bulk_layout():
            section = etree.SubElement(container, 'group', {'string': title})
            for name in names:
                self._bulk_add_field(section, name)

    @api.model
    def _get_default_form_view(self):
        form = etree.Element('form', {'string': self.env._('Bulk Update')})
        intro = etree.SubElement(form, 'div', {'class': 'text-muted mb-3'})
        intro.text = self.env._('Tick each field to change. A ticked field left empty is cleared. Selected records:') + ' '
        etree.SubElement(intro, 'field', {'name': 'bulk_record_count', 'class': 'fw-bold d-inline', 'readonly': '1'})
        self._bulk_form_sections(etree.SubElement(form, 'group', {'name': 'fields'}))
        footer = etree.SubElement(form, 'footer')
        etree.SubElement(footer, 'button', {
            'name': 'action_apply', 'type': 'object', 'string': self.env._('Update'), 'class': 'btn-primary'})
        etree.SubElement(footer, 'button', {
            'special': 'cancel', 'string': self.env._('Cancel'), 'class': 'btn-secondary'})
        return form

    # ------------------------------------------------------------------
    # Update
    # ------------------------------------------------------------------
    def _bulk_changed_names(self):
        """The fields the user asked to change."""
        self.ensure_one()
        names = [name for _title, section in self._bulk_layout() for name in section]
        return [
            name for name in names
            if (self[f'mode_{name}'] != 'none' if self._fields[name].type == 'many2many' else self[f'update_{name}'])
        ]

    def _bulk_field_label(self, name):
        return self.fields_get([name], ['string'])[name]['string']

    def _bulk_values(self):
        """The values written to every record."""
        vals = {}
        target = self.env[self._bulk_model]._fields
        for name in self._bulk_changed_names():
            field, value = self._fields[name], self[name]
            if field.type == 'many2many':
                mode = self[f'mode_{name}']
                if not value and mode != 'replace':
                    raise UserError(self.env._('Choose the %s to add or remove.', self._bulk_field_label(name)))
                if not value and self._bulk_is_required(name):
                    raise UserError(self.env._('%s can\'t be left empty.', self._bulk_field_label(name)))
                vals[name] = {
                    'add': [(4, record.id) for record in value],
                    'remove': [(3, record.id) for record in value],
                    'replace': [(6, 0, value.ids)],
                }[mode]
                continue
            if not value and self._bulk_is_required(name) and field.type not in ('integer', 'float', 'monetary'):
                raise UserError(self.env._('%s can\'t be left empty.', self._bulk_field_label(name)))
            if target[name].type == 'boolean':
                value = value == 'yes'
            vals[name] = value.id if field.type == 'many2one' else value
        return vals

    def _bulk_write(self, records, vals):
        """Write ``vals`` to ``records``; override for fields that need more than a write."""
        if vals:
            records.write(vals)

    def _bulk_records(self):
        return self.env[self._bulk_model].browse(self.bulk_record_ids or []).exists()

    def action_apply(self):
        self.ensure_one()
        if self._bulk_group and not self.env.user.has_group(self._bulk_group):
            raise AccessError(self.env._('You need the Bulk Update permission to do this.'))
        records = self._bulk_records()
        if not records:
            raise UserError(self.env._('Select the records to update first.'))
        if not self._bulk_changed_names():
            raise UserError(self.env._('Tick at least one field to change.'))
        self._bulk_write(records, self._bulk_values())
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': self.env._('%s records updated.', len(records)),
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
