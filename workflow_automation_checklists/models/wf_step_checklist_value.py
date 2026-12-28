# Part of Cliff's Country Crafts. See LICENSE file for full copyright and licensing details.

import pytz
from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import html2plaintext, is_html_empty

NUMERIC_TYPES = ('integer', 'float', 'monetary')
DATE_TYPES = ('date', 'datetime')
TEXT_TYPES = ('char', 'text', 'html')
RELATIONAL_TYPES = ('many2one', 'many2many')
SUPPORTED_TYPES = NUMERIC_TYPES + DATE_TYPES + TEXT_TYPES + RELATIONAL_TYPES + ('boolean', 'selection')

# Checklist fields filled in by the system or by the public form.
EXCLUDED_FIELDS = ('is_public', 'partner_id')
EXCLUDED_PREFIXES = ('activity_', 'message_', 'public_')


class WfStepChecklistValue(models.Model):
    """The value a Create Checklist step gives to one field of the checklist.

    Absolute: the value itself. Relative: worked out when the workflow runs.
    """

    _name = 'wf.step.checklist.value'
    _description = 'Workflow Step Checklist Field'
    _order = 'sequence, id'
    _rec_name = 'field_name'

    step_id = fields.Many2one('wf.step', string='Step', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    workflow_model_name = fields.Char(related='step_id.workflow_model_name', string='Workflow Model')

    # Technical: which field of the checklist, not a list users maintain.
    field_name = fields.Selection('_selection_field_name', string='Field', required=True)
    available_field_names = fields.Json(compute='_compute_available_field_names')
    field_type = fields.Char(compute='_compute_field_info', store=True)
    field_relation = fields.Char(compute='_compute_field_info', store=True)

    value_mode = fields.Selection(
        [('absolute', 'Absolute'), ('relative', 'Relative')],
        string='Value Type', required=True, default='absolute',
        help='Absolute: always the same value, chosen here.\n'
             'Relative: worked out each time the workflow runs, e.g. the current user, a field '
             'on the trigger record or a number of days from now.',
    )

    # ── Absolute ─────────────────────────────────────────────────────── #
    value_record_id = fields.Many2oneReference(string='Record', model_field='field_relation')
    value_selection = fields.Selection('_selection_value_selection', string='Option')
    available_selection_values = fields.Json(compute='_compute_available_selection_values')
    value_date = fields.Date(string='Date')
    value_datetime = fields.Datetime(string='Date and Time')
    value_integer = fields.Integer(string='Whole Number')
    value_float = fields.Float(string='Number')
    value_boolean = fields.Boolean(string='Yes / No')
    # Text: as typed when absolute, with its placeholders filled in when relative.
    value_text = fields.Text(string='Text')
    # sanitize='email_outgoing' keeps the editor's <t t-out> placeholders
    value_html = fields.Html(string='Formatted Text', sanitize='email_outgoing')

    # ── Relative ─────────────────────────────────────────────────────── #
    relative_source = fields.Selection(
        [
            ('now', 'When the Workflow Runs'),
            ('current_user', 'Current User'),
            ('current_company', 'Current Company'),
            ('record', 'The Trigger Record Itself'),
            ('text', 'Text with Placeholders'),
            ('record_field', 'Field on the Trigger Record'),
            ('variable', 'Result of an Earlier Step'),
        ],
        string='Take From',
    )
    available_sources = fields.Json(compute='_compute_available_sources')
    record_field_path = fields.Char(
        string='Record Field',
        help='Field on the trigger record, or on a record it links to.',
    )
    variable_name = fields.Char(
        string='Variable', help="The earlier step's 'Store Result As' name.",
    )
    date_offset = fields.Integer(string='Offset', default=0)
    date_offset_unit = fields.Selection(
        [('hours', 'Hours'), ('days', 'Days'), ('weeks', 'Weeks'), ('months', 'Months'), ('years', 'Years')],
        string='Offset Unit', default='days',
    )
    date_offset_direction = fields.Selection(
        [('after', 'After'), ('before', 'Before')], string='Offset Direction', default='after',
    )

    is_set = fields.Boolean(compute='_compute_value_summary')
    value_summary = fields.Char(string='Value', compute='_compute_value_summary')

    _field_unique = models.Constraint(
        'UNIQUE(step_id, field_name)', 'Each checklist field can only be set once per step.',
    )

    # ------------------------------------------------------------------ #
    # The checklist's fields                                               #
    # ------------------------------------------------------------------ #

    @api.model
    def _settable_fields(self):
        """{name: field} of the checklist fields a step can set, including the
        ones other modules add."""
        return {
            name: field for name, field in self.env['checklist.checklist']._fields.items()
            if field.store and field.type in SUPPORTED_TYPES and name not in models.MAGIC_COLUMNS
            and not (field.readonly or field.related or field.groups)
            and name not in EXCLUDED_FIELDS and not name.startswith(EXCLUDED_PREFIXES)
            and self._org_level_enabled(name)
        }

    @api.model
    def _org_level_enabled(self, name):
        """Hide the Organisation levels switched off in Settings (org_structure)."""
        if not (name.startswith('org_') and name.endswith('_id')) or 'org.config' not in self.env:
            return True
        return self.env['org.config']._is_enabled(name[len('org_'):-len('_id')])

    @api.model
    def _checklist_field_descriptions(self):
        # fields_get: translated, and with the Organisation levels' own labels
        return self.env['checklist.checklist'].sudo().fields_get(
            list(self._settable_fields()), ['string', 'selection'])

    @api.model
    def _selection_field_name(self):
        return sorted(
            ((name, info['string']) for name, info in self._checklist_field_descriptions().items()),
            key=lambda item: item[1].lower(),
        )

    @api.model
    def _selection_value_selection(self):
        return [
            (f'{name}:{value}', label)
            for name, info in self._checklist_field_descriptions().items()
            for value, label in info.get('selection') or []
        ]

    @api.depends('field_name')
    def _compute_field_info(self):
        settable = self._settable_fields()
        for value in self:
            field = settable.get(value.field_name)
            value.field_type = field.type if field else False
            value.field_relation = field.comodel_name if field and field.relational else False

    @api.depends('step_id.checklist_value_ids.field_name')
    def _compute_available_field_names(self):
        names = list(self._settable_fields())
        for value in self:
            used = set((value.step_id.checklist_value_ids - value - value._origin).mapped('field_name'))
            value.available_field_names = [name for name in names if name not in used]

    @api.depends('field_name')
    def _compute_available_selection_values(self):
        keys = [key for key, _label in self._selection_value_selection()]
        for value in self:
            value.available_selection_values = [
                key for key in keys if key.startswith(f'{value.field_name}:')]

    @api.depends('field_name', 'field_type', 'field_relation', 'workflow_model_name')
    def _compute_available_sources(self):
        for value in self:
            value.available_sources = value._get_available_sources()

    def _get_available_sources(self):
        """The relative sources that make sense for the field, best one first."""
        self.ensure_one()
        sources = []
        if self.field_type in DATE_TYPES:
            sources.append('now')
        elif self.field_type in TEXT_TYPES:
            sources.append('text')
        elif self.field_relation:
            if self.field_relation == 'res.users':
                sources.append('current_user')
            elif self.field_relation == 'res.company':
                sources.append('current_company')
            if self.field_relation == self.workflow_model_name:
                sources.append('record')
        if self.workflow_model_name:
            sources.append('record_field')
        return sources + ['variable']

    @api.onchange('field_name')
    def _onchange_field_name(self):
        """Another field: start its value again."""
        self.update({
            'value_record_id': False, 'value_selection': False, 'record_field_path': False,
            'relative_source': self._get_available_sources()[0] if self.field_name else False,
        })

    @api.onchange('value_mode')
    def _onchange_value_mode(self):
        if self.value_mode == 'relative' and self.field_name and not self.relative_source:
            self.relative_source = self._get_available_sources()[0]

    # ------------------------------------------------------------------ #
    # Checks                                                               #
    # ------------------------------------------------------------------ #

    @api.constrains('field_name', 'value_mode', 'relative_source', 'record_field_path', 'variable_name')
    def _check_relative_value(self):
        for value in self.filtered(lambda v: v.value_mode == 'relative'):
            label = value._field_label()
            if value.relative_source not in value._get_available_sources():
                raise ValidationError(_("%s: choose where its relative value comes from.", label))
            if value.relative_source == 'variable' and not value.variable_name:
                raise ValidationError(_("%s: give the variable that holds its value.", label))
            if value.relative_source == 'record_field':
                field = value._path_fields()[-1:]
                if not field:
                    raise ValidationError(_("%s: choose a field on the trigger record.", label))
                if not value._accepts(field[0]):
                    raise ValidationError(_(
                        "%(field)s can't be filled in from '%(source)s': it holds a different kind of value.",
                        field=label, source=field[0].string,
                    ))

    def _path_fields(self):
        """The fields along ``record_field_path``, or [] when it isn't valid."""
        self.ensure_one()
        result, model = [], self.workflow_model_name
        for name in (self.record_field_path or '').split('.'):
            field = self.env[model]._fields.get(name) if model in self.env else None
            if field is None:
                return []
            result.append(field)
            model = field.comodel_name if field.relational else None
        return result

    def _accepts(self, source):
        """Whether the value of the ``source`` field fits this checklist field."""
        kind = self.field_type
        if kind in RELATIONAL_TYPES:
            return source.relational and source.comodel_name == self.field_relation
        if kind in DATE_TYPES:
            return source.type in DATE_TYPES
        if kind in NUMERIC_TYPES:
            return source.type in NUMERIC_TYPES
        if kind == 'boolean':
            return source.type == 'boolean'
        if kind == 'selection':
            return source.type in ('selection', 'char')
        return source.type not in ('binary', 'json', 'properties', 'properties_definition')

    # ------------------------------------------------------------------ #
    # Summary shown in the list                                            #
    # ------------------------------------------------------------------ #

    def _field_label(self):
        self.ensure_one()
        return dict(self._selection_field_name()).get(self.field_name) or self.field_name or ''

    @api.depends(
        'field_name', 'field_type', 'field_relation', 'value_mode', 'value_record_id', 'value_selection',
        'value_date', 'value_datetime', 'value_integer', 'value_float', 'value_boolean', 'value_text',
        'value_html', 'relative_source', 'record_field_path', 'variable_name', 'date_offset',
        'date_offset_unit', 'date_offset_direction', 'workflow_model_name',
    )
    def _compute_value_summary(self):
        for value in self:
            text = value._relative_summary() if value.value_mode == 'relative' else value._absolute_summary()
            value.is_set = bool(text)
            value.value_summary = text or _('Not set')

    def _absolute_summary(self):
        kind = self.field_type
        if kind in RELATIONAL_TYPES:
            record = self._absolute_record()
            return record.sudo().display_name if record else ''
        if kind == 'selection':
            return dict(self._selection_value_selection()).get(self.value_selection, '')
        if kind == 'date':
            return self.value_date.strftime('%d/%m/%Y') if self.value_date else ''
        if kind == 'datetime':
            return self.step_id._wf_format_datetime(self.value_datetime)
        if kind == 'boolean':
            return _('Yes') if self.value_boolean else _('No')
        if kind == 'integer':
            return str(self.value_integer)
        if kind in NUMERIC_TYPES:
            return '%g' % self.value_float
        return self._text_summary()

    def _text_summary(self):
        text = self.value_text or ''
        if self.field_type == 'html':
            # Keep placeholders, which are elements without text, visible
            text = '' if self._html_is_empty() else (html2plaintext(self.value_html).strip() or _('Formatted text'))
        return text if len(text) <= 80 else text[:79] + '…'

    def _html_is_empty(self):
        return is_html_empty(self.value_html) and 't-out' not in (self.value_html or '')

    def _relative_summary(self):
        source = self.relative_source
        if source == 'text':
            return self._text_summary()
        if source == 'record_field':
            path = self._path_fields()
            text = path and _('Record: %s', ' › '.join(
                self.env[field.model_name].fields_get([field.name], ['string'])
                .get(field.name, {}).get('string') or field.string
                for field in path
            ))
        elif source == 'variable':
            text = self.variable_name and _('Variable: %s', self.variable_name)
        else:
            text = dict(self._fields['relative_source']._description_selection(self.env)).get(source)
        if text and self.field_type in DATE_TYPES and self.date_offset:
            labels = {
                name: dict(self._fields[name]._description_selection(self.env)).get(self[name], '').lower()
                for name in ('date_offset_unit', 'date_offset_direction')
            }
            text = f"{self.date_offset} {labels['date_offset_unit']} {labels['date_offset_direction']}: {text}"
        return text or ''

    # ------------------------------------------------------------------ #
    # Value                                                                #
    # ------------------------------------------------------------------ #

    def _absolute_record(self):
        """The chosen record, if it still exists."""
        if not self.value_record_id or self.field_relation not in self.env:
            return None
        return self.env[self.field_relation].browse(self.value_record_id).exists()

    def _resolve(self, record, run_context):
        """The value to create the checklist with, or None when there is none."""
        self.ensure_one()
        if self.value_mode == 'relative':
            return self._convert(self._relative_value(record, run_context))
        kind = self.field_type
        if kind in RELATIONAL_TYPES:
            return self._convert(self._absolute_record())
        if kind == 'selection':
            return (self.value_selection or '').partition(':')[2] or None
        if kind == 'date':
            return self.value_date or None
        if kind == 'datetime':
            return self.value_datetime or None
        if kind == 'boolean':
            return self.value_boolean
        if kind == 'integer':
            return self.value_integer
        if kind in NUMERIC_TYPES:
            return self.value_float
        if kind == 'html':
            return None if self._html_is_empty() else self.value_html
        return self.value_text or None

    def _relative_value(self, record, run_context):
        """The raw relative value; dates already include their offset."""
        source = self.relative_source
        if source == 'current_user':
            return self.env.user
        if source == 'current_company':
            return self.env.company
        if source == 'record':
            return record
        if source == 'text':
            is_html = self.field_type == 'html'
            return self.step_id._render_template(
                (self.value_html if is_html else self.value_text) or '',
                self.step_id._get_eval_context(record, run_context), html=is_html, display=True,
            )
        if source == 'now':
            value = fields.Datetime.now()
        elif source == 'variable':
            value = (run_context or {}).get('variables', {}).get(self.variable_name)
        elif not record or not self.record_field_path:
            return None
        else:
            value = record
            for name in self.record_field_path.split('.'):
                # Several linked records: relational values take them all, others the first
                value = value.mapped(name) if value._fields[name].relational else value[:1][name]
        return self._offset_date(value) if self.field_type in DATE_TYPES else value

    def _timezone(self):
        """Dates are worked out where the user is; scheduled workflows run as a
        user who may have no time zone, so then where the workflow's author is."""
        name = self.env.user.tz or self.step_id.workflow_id.create_uid.tz or self.env.company.partner_id.tz
        try:
            return pytz.timezone(name or 'UTC')
        except pytz.UnknownTimeZoneError:
            return pytz.utc

    def _offset_date(self, value):
        """``value`` moved by the offset, as a date or a UTC datetime."""
        if not value:
            return None
        zone = self._timezone()
        # fields.Date/Datetime also read the text an earlier step may return
        is_datetime = hasattr(value, 'hour') or (isinstance(value, str) and len(value) > 10)
        try:
            local = fields.Datetime.to_datetime(value)
        except ValueError as error:
            raise UserError(_("%(field)s: '%(value)s' is not a date.",
                              field=self._field_label(), value=value)) from error
        if is_datetime:
            local = pytz.utc.localize(local).astimezone(zone).replace(tzinfo=None)
        if self.date_offset:
            sign = -1 if self.date_offset_direction == 'before' else 1
            local += relativedelta(**{self.date_offset_unit or 'days': sign * self.date_offset})
        if self.field_type == 'date':
            return local.date()
        return zone.localize(local).astimezone(pytz.utc).replace(tzinfo=None)

    def _convert(self, value):
        """Fit a relative value (or chosen record) to the checklist field."""
        kind = self.field_type
        if value is None or (value is False and kind != 'boolean'):
            return None
        if kind in RELATIONAL_TYPES:
            if isinstance(value, int):
                value = self.env[self.field_relation].browse(value).exists()
            if not isinstance(value, models.BaseModel) or value._name != self.field_relation:
                raise UserError(_("%s: the value is not the right kind of record.", self._field_label()))
            if not value:
                return None
            return value[0].id if kind == 'many2one' else [fields.Command.set(value.ids)]
        if kind == 'selection':
            if f'{self.field_name}:{value}' not in dict(self._selection_value_selection()):
                raise UserError(_("%(field)s: '%(value)s' is not one of its options.",
                                  field=self._field_label(), value=value))
            return value
        if kind == 'boolean':
            return bool(value)
        if kind in NUMERIC_TYPES:
            try:
                return int(value) if kind == 'integer' else float(value)
            except (TypeError, ValueError) as error:
                raise UserError(_("%(field)s: '%(value)s' is not a number.",
                                  field=self._field_label(), value=value)) from error
        if kind in TEXT_TYPES:
            if self.relative_source == 'text':
                return value or None
            # Markup (Html fields) stays formatted in Html fields only
            if hasattr(value, '__html__'):
                return value if kind == 'html' else html2plaintext(value)
            return str(self.step_id._format_placeholder_value(value)) or None
        return value
