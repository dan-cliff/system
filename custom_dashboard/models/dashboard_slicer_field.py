import datetime
import math

import pytz
from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.misc import get_lang

from .shared_fields import shared_field_key, shared_field_name

VALUE_TYPES = ('many2one', 'many2many', 'selection', 'boolean', 'char')
DATE_TYPES = ('date', 'datetime')
NUMBER_TYPES = ('integer', 'float', 'monetary')
SLICEABLE_TYPES = VALUE_TYPES + DATE_TYPES + NUMBER_TYPES
# Most values one slicer field lists, and most a viewer can pick at once.
MAX_OPTIONS = 1000

# Technical: each one is drawn by code (slicer_pane.xml).
SLICER_CONTROLS = [
    ('dropdown', 'Dropdown'),
    ('list', 'List'),
    ('buttons', 'Buttons'),
]
# Technical: each one is worked out in code (see _period_bounds).
SLICER_PERIODS = [
    ('today', 'Today'),
    ('yesterday', 'Yesterday'),
    ('this_week', 'This week'),
    ('last_week', 'Last week'),
    ('this_month', 'This month'),
    ('last_month', 'Last month'),
    ('this_quarter', 'This quarter'),
    ('last_quarter', 'Last quarter'),
    ('this_year', 'This year'),
    ('last_year', 'Last year'),
    ('last_7_days', 'Last 7 days'),
    ('last_30_days', 'Last 30 days'),
    ('last_90_days', 'Last 90 days'),
    ('last_12_months', 'Last 12 months'),
    ('next_7_days', 'Next 7 days'),
    ('next_30_days', 'Next 30 days'),
]


class CustomDashboardSlicerField(models.Model):
    """One filter in a slicer widget: a field of a model that the people
    viewing the dashboard can pick values or a range for.

    What they pick is a *selection*, a plain dict sent by the browser:
    ``{'values': [...]}`` for fields with separate values (False is "None"),
    ``{'period': code}`` or ``{'from': 'yyyy-mm-dd', 'to': ...}`` for dates
    and ``{'from': number, 'to': number}`` for numbers. It can come from a
    public page, so it is always cleaned before use (``_clean_selection``).
    """
    _name = 'custom.dashboard.slicer.field'
    _description = 'Dashboard Slicer Field'
    _order = 'sequence, id'

    slicer_id = fields.Many2one(
        'custom.dashboard.widget', string='Slicer', required=True, ondelete='cascade', index=True,
    )
    sequence = fields.Integer(string='Sequence', default=10)
    name = fields.Char(string='Label', translate=True, help='Leave empty to use the name of the field.')
    model_id = fields.Many2one(
        'ir.model', string='Model', required=True, ondelete='cascade',
        domain=[('transient', '=', False), ('abstract', '=', False)],
    )
    model_name = fields.Char(related='model_id.model', string='Model Name')
    field_id = fields.Many2one(
        'ir.model.fields', string='Field', required=True, ondelete='cascade',
        domain="[('model_id', '=', model_id), ('store', '=', True), ('ttype', 'in', %s)]" % (list(SLICEABLE_TYPES),),
    )
    field_name = fields.Char(related='field_id.name', string='Field Name')
    field_type = fields.Selection(related='field_id.ttype', string='Field Type')
    control = fields.Selection(
        SLICER_CONTROLS, string='Show As', default='dropdown', required=True,
        help='Dropdown takes the least room. List shows every value with a check box. '
             'Buttons suit fields with a handful of values.',
    )
    single_select = fields.Boolean(string='One Value Only', help='Picking a value replaces the one picked before.')
    default_period = fields.Selection(
        SLICER_PERIODS, string='Starting Period',
        help='The period the slicer is set to when the dashboard opens. Leave empty to start with all dates.',
    )
    applies_to = fields.Char(string='Filters', compute='_compute_applies_to')

    @api.depends('model_id', 'field_id')
    def _compute_applies_to(self):
        for line in self:
            if not line.field_id or not line.model_id:
                line.applies_to = False
            elif line._shared_key():
                line.applies_to = _('Widgets of every model with the shared field "%s"', line._field_string())
            else:
                line.applies_to = _('%s widgets', line.model_id.name)

    @api.onchange('model_id')
    def _onchange_model_id(self):
        for line in self:
            if line.field_id.model_id != line.model_id:
                line.field_id = False

    @api.onchange('field_id')
    def _onchange_field_id(self):
        for line in self:
            if line.field_type not in DATE_TYPES:
                line.default_period = False

    @api.constrains('model_id', 'field_id')
    def _check_field(self):
        for line in self:
            if line.field_id.model_id != line.model_id:
                raise ValidationError(_(
                    'Field "%(field)s" does not belong to model "%(model)s".',
                    field=line.field_id.field_description, model=line.model_id.name,
                ))
            if line.field_type not in SLICEABLE_TYPES or not line.field_id.store:
                raise ValidationError(_('Field "%s" cannot be used in a slicer.', line.field_id.field_description))

    # ------------------------------------------------------------------
    # What the field filters
    # ------------------------------------------------------------------
    def _kind(self):
        """How the field is filtered: 'values', 'date' or 'number'."""
        self.ensure_one()
        if self.field_type in DATE_TYPES:
            return 'date'
        return 'number' if self.field_type in NUMBER_TYPES else 'values'

    def _orm_field(self):
        """The ORM field, or None when its model or the field is gone."""
        self.ensure_one()
        if not self.model_name or self.model_name not in self.env:
            return None
        return self.env[self.model_name]._fields.get(self.field_name)

    def _shared_key(self):
        """Key in SHARED_FIELDS when the field is a shared one, else None."""
        return shared_field_key(self._orm_field())

    def _target_field(self, Model):
        """Name of the field of ``Model`` this slicer field filters, or None
        when it does not concern that model: only its own model, or any
        model that has the same shared field."""
        self.ensure_one()
        field = self._orm_field()
        if field is None:
            return None
        if Model._name == self.model_name:
            return field.name
        key = shared_field_key(field)
        return shared_field_name(Model, key, field.comodel_name) if key else None

    def _readable(self, data_env):
        """Whether ``data_env``'s user may read the field."""
        self.ensure_one()
        return bool(
            self._orm_field() is not None
            and self.field_name in data_env[self.model_name].fields_get([self.field_name], ['type'])
        )

    def _label(self, data_env=None):
        self.ensure_one()
        return self.name or self._field_string(data_env)

    def _field_string(self, data_env=None):
        # fields_get rather than the field's own name: it has the user's
        # language and the labels of Organisational Management.
        Model = (data_env if data_env is not None else self.env)[self.model_name]
        info = Model.fields_get([self.field_name], ['string']).get(self.field_name)
        return info['string'] if info else self.sudo().field_id.field_description

    # ------------------------------------------------------------------
    # Selections
    # ------------------------------------------------------------------
    def _default_selection(self):
        self.ensure_one()
        if self._kind() == 'date' and self.default_period:
            return {'period': self.default_period}
        return None

    def _clean_selection(self, selection):
        """``selection`` with only valid parts, or None when nothing is picked."""
        self.ensure_one()
        if not isinstance(selection, dict):
            return None
        kind = self._kind()
        if kind == 'values':
            values = selection.get('values')
            if not isinstance(values, list):
                return None
            expected = {'many2one': int, 'many2many': int, 'boolean': bool}.get(self.field_type, str)
            clean = []
            for value in values[:MAX_OPTIONS]:
                # type() rather than isinstance(): True is an int too.
                if (value is False or type(value) is expected) and value not in clean:
                    clean.append(value)
            if self.single_select:
                clean = clean[:1]
            return {'values': clean} if clean else None
        if kind == 'date' and selection.get('period') in dict(SLICER_PERIODS):
            return {'period': selection['period']}
        parse = self._parse_date if kind == 'date' else self._parse_number
        clean = {key: parse(selection.get(key)) for key in ('from', 'to')}
        clean = {key: value for key, value in clean.items() if value is not None}
        return clean or None

    @api.model
    def _parse_date(self, value):
        try:
            return datetime.date.fromisoformat(value)
        except (TypeError, ValueError):
            return None

    @api.model
    def _parse_number(self, value):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return None
        return value

    def _selection_domain(self, data_env, fname, selection):
        """Domain on field ``fname`` for a cleaned ``selection``."""
        self.ensure_one()
        if 'values' in selection:
            return [(fname, 'in', selection['values'])]
        start, end = selection.get('from'), selection.get('to')
        if 'period' in selection:
            start, end = self._period_bounds(data_env, selection['period'])
        if self.field_type == 'datetime':
            # Whole days in the viewer's time zone; datetimes are stored in UTC.
            domain = []
            if start is not None:
                domain.append((fname, '>=', self._day_start(data_env, start)))
            if end is not None and end < datetime.date.max:
                domain.append((fname, '<', self._day_start(data_env, end + relativedelta(days=1))))
            return domain
        return [
            (fname, operator, value)
            for operator, value in (('>=', start), ('<=', end)) if value is not None
        ]

    @api.model
    def _day_start(self, data_env, day):
        midnight = datetime.datetime.combine(day, datetime.time())
        try:
            return data_env.tz.localize(midnight).astimezone(pytz.utc).replace(tzinfo=None)
        except OverflowError:  # the very first or last day of the calendar
            return midnight

    @api.model
    def _period_bounds(self, data_env, period):
        """First and last day of ``period``, as seen by ``data_env``'s user."""
        today = fields.Date.context_today(self.with_env(data_env))
        day = relativedelta(days=1)
        rolling = {
            'last_7_days': (today - 6 * day, today),
            'last_30_days': (today - 29 * day, today),
            'last_90_days': (today - 89 * day, today),
            'last_12_months': (today - relativedelta(months=12) + day, today),
            'next_7_days': (today, today + 6 * day),
            'next_30_days': (today, today + 29 * day),
            'today': (today, today),
            'yesterday': (today - day, today - day),
        }
        if period in rolling:
            return rolling[period]
        which, unit = period.split('_')
        if unit == 'week':
            first_weekday = int(get_lang(data_env).week_start or 1)
            start = today - relativedelta(days=(today.isoweekday() - first_weekday) % 7)
            step = relativedelta(weeks=1)
        elif unit == 'month':
            start, step = today.replace(day=1), relativedelta(months=1)
        elif unit == 'quarter':
            start = today.replace(month=(today.month - 1) // 3 * 3 + 1, day=1)
            step = relativedelta(months=3)
        else:
            start, step = today.replace(month=1, day=1), relativedelta(years=1)
        if which == 'last':
            start -= step
        return start, start + step - day

    # ------------------------------------------------------------------
    # Front-end API
    # ------------------------------------------------------------------
    def _get_config(self):
        self.ensure_one()
        return {
            'id': self.id,
            'label': self._label(),
            'kind': self._kind(),
            'integer': self.field_type == 'integer',
            'control': self.control,
            'single': self.single_select,
            'default': self._default_selection(),
            'periods': [
                {'code': code, 'label': label}
                for code, label in self._fields['default_period']._description_selection(self.env)
            ] if self._kind() == 'date' else [],
        }

    def _get_options(self, data_env, filters):
        """The values to pick from: those found on records the user can read.

        A shared field offers the values used by any widget that follows it.
        The picks in the other slicer fields narrow the list down (``filters``
        as in ``custom.dashboard._slicer_filters``), but values already picked
        stay listed so they can be cleared.
        """
        self.ensure_one()
        picked = next((sel['values'] for line, sel in filters if line == self), [])
        others = [(line, sel) for line, sel in filters if line != self]
        model_names = [self.model_name]
        if self._shared_key():
            widgets = self.slicer_id.dashboard_id.widget_ids.filtered(lambda w: w.slicer_mode != 'ignore')
            model_names += [name for name in widgets.mapped('model_name') if name]
        found, narrowed = {}, {}
        for model_name in dict.fromkeys(model_names):
            if model_name not in data_env or not data_env[model_name].has_access('read'):
                continue
            Model = data_env[model_name]
            fname = self._target_field(Model)
            if not fname or fname not in Model.fields_get([fname], ['type']):
                continue
            domain = []
            for line, selection in others:
                target = line._target_field(Model)
                if target:
                    domain += line._selection_domain(data_env, target, selection)
            self._collect_values(Model, fname, domain, narrowed)
            if picked:
                # Only values that are really there: a made-up id must not
                # reveal the name of a record.
                self._collect_values(Model, fname, [(fname, 'in', picked)], found)
        raws = dict(narrowed)
        raws.update((value, raw) for value, raw in found.items() if value in picked)
        ir_field = self.sudo().field_id
        widget = self.slicer_id
        keys = widget._sort_axis(
            data_env[self.model_name], ir_field, None, 'sequence', list(raws),
            lambda value: raws[value], lambda value: 0,
        )
        return {
            'options': [
                {'value': value, 'label': widget._format_group(ir_field, None, raws[value])}
                for value in keys[:MAX_OPTIONS]
            ],
            'truncated': len(keys) > MAX_OPTIONS,
        }

    def _collect_values(self, Model, fname, domain, result):
        """Add ``{value sent to the browser: raw value}`` to ``result``."""
        rows = Model._read_group(domain, [fname], limit=MAX_OPTIONS + 1)
        for (raw,) in rows:
            if isinstance(raw, models.BaseModel):
                value = raw.id or False
            elif self.field_type == 'boolean':
                raw = value = bool(raw)
            else:
                value = raw or False
            result.setdefault(value, raw)
