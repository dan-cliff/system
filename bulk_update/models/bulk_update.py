import ast
import json
from collections import defaultdict

from lxml import etree

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools.safe_eval import safe_eval

FIELD_TYPES = ('char', 'text', 'integer', 'float', 'monetary', 'boolean', 'date', 'datetime', 'selection',
               'many2one', 'many2many')
# Technical and identity models: never changed in bulk
TECHNICAL_MODELS = ('res.users', 'res.groups', 'res.company')
TECHNICAL_PREFIXES = ('ir.', 'base.', 'bus.', 'mail.', 'discuss.', 'fetchmail.', 'iap.', 'payment.',
                      'res.config', 'res.users.', 'res.groups.', 'permission.')
# Archiving is in the Actions menu; codes that identify one record are never shared
EXCLUDED_FIELDS = (*models.MAGIC_COLUMNS, 'active', 'display_name', 'barcode', 'default_code', 'serial_number')
# Widgets of the form that the dialog shows too
WIDGETS = ('year_date', 'color_picker', 'many2one_avatar_user')
SAMPLE = 100


class BulkUpdate(models.AbstractModel):
    """Everything runs with the user's own rights: this only makes many writes one."""
    _name = 'bulk.update'
    _description = 'Bulk Update'

    # ------------------------------------------------------------
    # Which fields
    # ------------------------------------------------------------

    @api.model
    def _has_bulk_update(self, model):
        if model not in self.env or not self.env.user.has_group('bulk_update.group_bulk_update'):
            return False
        Model = self.env[model]
        return getattr(Model, '_bulk_update', True) and Model._auto and not Model._abstract and not Model._transient \
            and model not in TECHNICAL_MODELS and not model.startswith(TECHNICAL_PREFIXES) \
            and Model.has_access('write')

    @api.model
    def _form_rules(self, model, view_id=False):
        """{field: [rule]} of the fields that can be edited on the form. A rule has
        the node's conditions; a field is editable when one of its rules allows it."""
        arch = self.env[model].get_view(view_id or None, 'form')['arch']
        root = etree.fromstring(arch)
        rules = defaultdict(list)
        if str(root.get('edit', '1')).lower() in ('0', 'false'):
            return rules
        for node in root.iter('field'):
            ancestors = list(node.iterancestors())
            if any(ancestor.tag == 'field' for ancestor in ancestors):
                continue
            options = node.get('options') or ''
            if node.get('widget') == 'statusbar' and 'clickable' not in options or node.get('password'):
                # steps of a workflow are taken with its buttons
                continue
            hidden = [n.get('invisible') for n in (node, *ancestors) if n.get('invisible')]
            readonly = node.get('readonly')
            if any(self._is_always(expression) for expression in (*hidden, readonly)):
                continue
            rules[node.get('name')].append({
                'invisible': hidden, 'readonly': readonly, 'required': node.get('required'),
                'domain': node.get('domain'), 'widget': node.get('widget'), 'string': node.get('string')})
        return rules

    @api.model
    def _is_always(self, expression):
        try:
            return bool(ast.literal_eval(expression or 'False'))
        except (ValueError, SyntaxError):
            return False

    @api.model
    def _bulk_fields(self, model, view_id=False):
        """{field: rules} that can be updated in bulk; a field without rules always can."""
        if not self._has_bulk_update(model):
            return {}
        Model = self.env[model]
        rules = self._form_rules(model, view_id)
        names = getattr(Model, '_bulk_update_fields', None)
        explicit = names is not None
        if not explicit:
            names = [name for name in rules if name != Model._rec_name]
        exclude = (*EXCLUDED_FIELDS, *self._unique_fields(Model), *getattr(Model, '_bulk_update_exclude', ()))
        result = {}
        for name in names:
            field = Model._fields.get(name)
            if not field or name in exclude or field.type not in FIELD_TYPES or not (field.store or field.inverse) \
                    or not Model._has_field_access(field, 'write'):
                continue
            # readonly on the field counts unless its place on the form says otherwise
            usable = [rule for rule in rules.get(name, []) if rule['readonly'] is not None or not field.readonly]
            if usable or explicit:
                result[name] = usable
        return result

    @api.model
    def _unique_fields(self, Model):
        """Fields that can't have the same value on two records (of a company)."""
        self.env.cr.execute("""
            SELECT array_agg(a.attname)
              FROM pg_index i
              JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
             WHERE i.indrelid = %s::regclass AND i.indisunique AND NOT i.indisprimary AND i.indexprs IS NULL
             GROUP BY i.indexrelid""", [Model._table])
        columns = [set(names) - {'company_id'} for names, in self.env.cr.fetchall()]
        return [name for names in columns if len(names) == 1 for name in names]

    # ------------------------------------------------------------
    # The conditions of the form, per record
    # ------------------------------------------------------------

    @api.model
    def _evaluate(self, expression, record):
        names = {node.id for node in ast.walk(ast.parse(expression.strip(), mode='eval')) if isinstance(node, ast.Name)}
        values = {'uid': self.env.uid, 'context': dict(self.env.context), 'id': record.id,
                  'today': fields.Date.to_string(fields.Date.context_today(self)),
                  'now': fields.Datetime.to_string(fields.Datetime.now()),
                  'context_today': lambda: fields.Date.context_today(self),
                  'allowed_company_ids': self.env.companies.ids}
        for name in names:
            if name in record._fields and name != 'id':
                field, value = record._fields[name], record[name]
                if field.type == 'many2one':
                    value = value.id
                elif field.type in ('one2many', 'many2many'):
                    value = value.ids
                elif field.type in ('date', 'datetime'):
                    value = field.to_string(value) if value else False
                values[name] = value
        return safe_eval(expression.strip(), values)

    @api.model
    def _open_rule(self, rules, record):
        """The rule that lets the field be edited on this record, or None. A condition
        that can't be evaluated here counts as locked."""
        for rule in rules:
            try:
                if not any(self._evaluate(expression, record) for expression in rule['invisible']) \
                        and not (rule['readonly'] and self._evaluate(rule['readonly'], record)):
                    return rule
            except Exception:  # noqa: BLE001 - whatever the view has in it
                continue
        return None

    # ------------------------------------------------------------
    # Called by the list
    # ------------------------------------------------------------

    @api.model
    def has_fields(self, model, view_id=False):
        return bool(self._bulk_fields(model, view_id))

    @api.model
    def get_fields(self, model, ids, view_id=False):
        """Describe the fields for the dialog: those open on at least one of the records."""
        Model = self.env[model]
        sample = Model.browse(ids[:SAMPLE]).exists()._filtered_access('write')
        bulk_fields = self._bulk_fields(model, view_id)
        infos = Model.fields_get(list(bulk_fields))
        result = []
        for name, rules in bulk_fields.items():
            if name not in infos or (rules and not any(self._open_rule(rules, record) for record in sample)):
                continue
            info, field = infos[name], Model._fields[name]
            rule = rules[0] if rules else {}
            result.append({
                'name': name, 'type': 'float' if field.type == 'monetary' else field.type,
                'string': rule.get('string') or info['string'], 'help': info.get('help') or '',
                'relation': info.get('relation') or False, 'selection': info.get('selection') or [],
                'domain': self._static_domain(rule.get('domain') or info.get('domain')) or [],
                'required': bool(field.required) or self._is_always(rule.get('required')),
                'widget': rule.get('widget') if rule.get('widget') in WIDGETS else False})
        return sorted(result, key=lambda info: info['string'].lower())

    @api.model
    def _static_domain(self, domain):
        """The domain when it is the same for every record, else None."""
        if not domain or isinstance(domain, (list, tuple)):
            return list(domain or [])
        try:
            domain = safe_eval(domain, {'uid': self.env.uid, 'allowed_company_ids': self.env.companies.ids})
            json.dumps(domain)
            return domain
        except Exception:  # noqa: BLE001 - it needs values of the record
            return None

    @api.model
    def _is_allowed_value(self, record, field, rule, values):
        """Whether the value is one the form would offer on this record."""
        domain = rule.get('domain') or field.get_description(self.env, ['domain']).get('domain')
        if not domain or not values:
            return True
        if isinstance(domain, str):
            try:
                domain = self._evaluate(domain, record)
            except Exception:  # noqa: BLE001 - the model's own checks remain
                return True
        return len(values.filtered_domain(domain)) == len(values)

    @api.model
    def apply(self, model, ids, changes, view_id=False):
        """Write the changes, with the user's rights, where the form would allow them.

        :param changes: [{'name': field, 'mode': 'set' | 'clear' | 'add' | 'remove', 'value': value}]
        :return: {'updated': number of records, 'skipped': [{'name': record, 'reason': text}]}
        """
        if not self.env.user.has_group('bulk_update.group_bulk_update'):
            raise AccessError(_("You need the Bulk Update permission to change many records at once."))
        bulk_fields = self._bulk_fields(model, view_id)
        if not bulk_fields:
            raise AccessError(_("These records can't be updated in bulk."))
        if not changes:
            raise UserError(_("Choose at least one field to change."))
        Model = self.env[model]
        for change in changes:
            if change['name'] not in bulk_fields:
                raise AccessError(_("%s can't be updated in bulk.", change['name']))
        labels = {name: info['string'] for name, info in Model.fields_get([c['name'] for c in changes]).items()}
        records = Model.browse(ids).exists()
        writable = records._filtered_access('write')
        skipped = [{'name': record.sudo().display_name, 'reason': _("you may not edit it")}
                   for record in records - writable]
        groups, by_key = defaultdict(list), {}
        for record in writable:
            vals, reasons = {}, []
            for change in changes:
                name, field = change['name'], Model._fields[change['name']]
                rules = bulk_fields[name]
                rule = self._open_rule(rules, record) if rules else {}
                if rule is None:
                    reasons.append(_("%s is locked", labels[name]))
                    continue
                value, comodel = self._change_value(field, change, labels[name])
                if change['mode'] == 'clear' or (change['mode'] == 'set' and field.type != 'boolean' and not value
                                                 and field.type not in ('integer', 'float', 'monetary')):
                    if field.required or self._is_required(rule, record):
                        reasons.append(_("%s can't be empty", labels[name]))
                        continue
                elif comodel is not None and change['mode'] != 'remove' \
                        and not self._is_allowed_value(record, field, rule, comodel):
                    reasons.append(_("%s doesn't allow this value", labels[name]))
                    continue
                vals[name] = value
            if reasons:
                skipped.append({'name': record.display_name, 'reason': ', '.join(reasons)})
            if vals:
                key = json.dumps(vals, sort_keys=True, default=str)
                by_key[key] = vals
                groups[key].append(record.id)
        for key, record_ids in groups.items():
            Model.browse(record_ids).write(by_key[key])
        return {'updated': sum(map(len, groups.values())), 'skipped': skipped}

    @api.model
    def _is_required(self, rule, record):
        try:
            return bool(rule.get('required') and self._evaluate(rule['required'], record))
        except Exception:  # noqa: BLE001
            return False

    @api.model
    def _change_value(self, field, change, label):
        """(value for write, the related records it points to or None)"""
        mode, value = change['mode'], change.get('value')
        if field.type == 'many2many':
            comodel = self.env[field.comodel_name].browse(value or [])
            if mode in ('add', 'remove'):
                if not value:
                    raise UserError(_("Choose what to change for %s.", label))
                return [(4 if mode == 'add' else 3, res_id) for res_id in comodel.ids], comodel
            return [(6, 0, comodel.ids if mode == 'set' else [])], comodel
        if mode not in ('set', 'clear'):
            raise UserError(_("%s can only be set or cleared.", label))
        if mode == 'clear':
            return False, None
        if field.type == 'many2one':
            return value or False, self.env[field.comodel_name].browse(value or [])
        return value, None
