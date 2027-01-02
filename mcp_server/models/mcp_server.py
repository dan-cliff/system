# -*- coding: utf-8 -*-
"""The MCP tools: what Claude can ask this Odoo to do.

Everything here runs as the signed-in user (the controller switches the
environment to them), so Odoo's access rights, record rules, permission roles
and Organisation scoping apply to every call. On top of that, only models an
administrator exposed (``mcp.model``) can be used, with the operations ticked
there, and hidden or sensitive fields never leave Odoo.
"""
import inspect
import json
import logging
import re
from datetime import date, datetime

import psycopg2
import pytz

from odoo import api, fields, models
from odoo.exceptions import AccessError, MissingError, UserError, ValidationError
from odoo.fields import Command
from odoo.service.model import get_public_method
from odoo.tools import html2plaintext

from .mcp_model import is_sensitive_field

_logger = logging.getLogger(__name__)

SERVER_NAME = 'odoo-mcp-server'
SERVER_VERSION = '1.0.0'

DEFAULT_LIMIT = 20
DEFAULT_MAX_RECORDS = 200
MAX_IDS = 500
MAX_TEXT = 4000            # characters per text value
MAX_X2MANY = 50            # ids listed per one2many / many2many value
MAX_OUTPUT = 300_000       # characters per tool result

DATE_FORMAT = '%d/%m/%Y'
DATETIME_FORMAT = '%d/%m/%Y %H:%M:%S'
DATE_RE = re.compile(r'^\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*$')
DATETIME_RE = re.compile(r'^\s*(\d{1,2})/(\d{1,2})/(\d{4})[ T](\d{1,2}):(\d{2})(?::(\d{2}))?\s*$')
ORDER_RE = re.compile(r'^\s*[a-z_][a-z0-9_]*(\s+(asc|desc))?(\s*,\s*[a-z_][a-z0-9_]*(\s+(asc|desc))?)*\s*$', re.I)
GROUPBY_GRANULARITIES = {'day', 'week', 'month', 'quarter', 'year'}
AGGREGATES = {'sum', 'avg', 'min', 'max', 'count', 'count_distinct', 'bool_and', 'bool_or'}
DOMAIN_OPERATORS = {'&', '|', '!'}

# Left out of the default field list (still available when asked for by name).
NOISY_PREFIXES = ('message_', 'activity_', 'website_message', '__', 'rating_', 'access_')
NOISY_TYPES = {'binary', 'one2many', 'html', 'properties', 'properties_definition', 'json'}


class McpToolError(Exception):
    """A problem with a tool call that Claude should see and can fix."""


class McpServer(models.AbstractModel):
    _name = 'mcp.server'
    _description = 'MCP Server'

    # ════════════════════════════════════════════════════════════════
    # Protocol entry points (called by the controller)
    # ════════════════════════════════════════════════════════════════
    @api.model
    def _mcp_server_info(self):
        return {'name': SERVER_NAME, 'title': 'Odoo', 'version': SERVER_VERSION}

    @api.model
    def _mcp_instructions(self):
        user = self.env.user
        companies = ', '.join(user.company_ids.mapped('name'))
        return (
            "This server gives access to records in the Odoo ERP at %(url)s, as the Odoo user "
            "%(user)s (companies: %(companies)s, time zone: %(tz)s). Only models an administrator "
            "exposed are available, and only records this user may see.\n"
            "Workflow: call list_models to see what is available, describe_model to learn a model's "
            "fields, then search_records / count_records / aggregate_records. Prefer count_records "
            "and aggregate_records over fetching many records for totals.\n"
            "Domains use Odoo syntax: a JSON list of [field, operator, value] conditions, combined "
            "with AND by default, with '|' / '&' / '!' prefix operators, e.g. "
            "[\"|\", [\"state\", \"=\", \"sale\"], [\"amount_total\", \">\", 1000]]. Follow relations "
            "with dots, e.g. [\"partner_id.name\", \"ilike\", \"smith\"].\n"
            "Dates are shown as dd/mm/yyyy and date-times as dd/mm/yyyy HH:MM:SS in the user's time "
            "zone. Give dates as dd/mm/yyyy (or yyyy-mm-dd) and date-times as dd/mm/yyyy HH:MM (the "
            "user's time zone) or yyyy-mm-dd HH:MM:SS (UTC). Today is %(today)s.\n"
            "Many2one values are returned as {\"id\", \"name\"}; set them with the id. Set "
            "one2many/many2many fields with a list of ids (replaces the current ones).\n"
            "Before creating, changing, deleting or running an action, tell the user exactly what "
            "you are about to do."
        ) % {
            'url': self.env['ir.config_parameter'].sudo().get_param('web.base.url'),
            'user': '%s (%s)' % (user.name, user.login),
            'companies': companies or '-',
            'tz': self._mcp_tz().zone,
            'today': fields.Date.context_today(self).strftime(DATE_FORMAT),
        }

    @api.model
    def _mcp_tools(self):
        """Tool definitions for tools/list, limited to what this user can use."""
        readable = self._mcp_models_for('read')
        creatable = self._mcp_models_for('create')
        writable = self._mcp_models_for('write')
        deletable = self._mcp_models_for('delete')
        actionable = [m for m in readable if self._mcp_config(m).method_ids]

        def model_prop(names):
            prop = {'type': 'string', 'description': 'Technical model name, e.g. res.partner.'}
            if names:
                prop['enum'] = names
            return prop

        domain_prop = {
            'type': 'array',
            'description': 'Odoo domain: a list of [field, operator, value] conditions and '
                           "'|', '&', '!' operators. Empty = all records.",
            'items': {},
            'default': [],
        }
        fields_prop = {
            'type': 'array', 'items': {'type': 'string'},
            'description': 'Field names to return. Leave empty for the main fields '
                           '(binary, html and one2many fields only when named).',
        }
        ids_prop = {
            'type': 'array', 'items': {'type': 'integer'}, 'minItems': 1, 'maxItems': MAX_IDS,
            'description': 'Record ids.',
        }
        read_only = {'readOnlyHint': True, 'destructiveHint': False, 'idempotentHint': True, 'openWorldHint': False}

        tools = [
            {
                'name': 'list_models',
                'title': 'List models',
                'description': 'List the Odoo models available here, with notes about each one and '
                               'what can be done with it (read, create, write, delete, actions).',
                'inputSchema': {'type': 'object', 'properties': {}},
                'annotations': read_only,
            },
            {
                'name': 'describe_model',
                'title': 'Describe a model',
                'description': "List a model's fields: name, label, type, whether it is required or "
                               'read-only, the related model of relational fields and the choices '
                               'of selection fields.',
                'inputSchema': {
                    'type': 'object',
                    'properties': {'model': model_prop(readable)},
                    'required': ['model'],
                },
                'annotations': read_only,
            },
            {
                'name': 'search_records',
                'title': 'Search records',
                'description': 'Find records matching a domain and return their fields. Returns the '
                               'total number of matches too, so page with offset when needed.',
                'inputSchema': {
                    'type': 'object',
                    'properties': {
                        'model': model_prop(readable),
                        'domain': domain_prop,
                        'fields': fields_prop,
                        'limit': {'type': 'integer', 'minimum': 1, 'maximum': self._mcp_max_records(),
                                  'default': DEFAULT_LIMIT},
                        'offset': {'type': 'integer', 'minimum': 0, 'default': 0},
                        'order': {'type': 'string', 'description': "Sort order, e.g. 'date_order desc, id'."},
                    },
                    'required': ['model'],
                },
                'annotations': read_only,
            },
            {
                'name': 'read_records',
                'title': 'Read records',
                'description': 'Read the fields of records by id.',
                'inputSchema': {
                    'type': 'object',
                    'properties': {'model': model_prop(readable), 'ids': ids_prop, 'fields': fields_prop},
                    'required': ['model', 'ids'],
                },
                'annotations': read_only,
            },
            {
                'name': 'count_records',
                'title': 'Count records',
                'description': 'Count the records matching a domain.',
                'inputSchema': {
                    'type': 'object',
                    'properties': {'model': model_prop(readable), 'domain': domain_prop},
                    'required': ['model'],
                },
                'annotations': read_only,
            },
            {
                'name': 'aggregate_records',
                'title': 'Group and total records',
                'description': "Group records and total them, like a pivot table. groupby takes field "
                               "names, with ':day', ':week', ':month', ':quarter' or ':year' for "
                               "dates (e.g. 'date_order:month'). aggregates takes 'field:sum', "
                               "':avg', ':min', ':max', ':count_distinct'; the record count is "
                               'always included.',
                'inputSchema': {
                    'type': 'object',
                    'properties': {
                        'model': model_prop(readable),
                        'domain': domain_prop,
                        'groupby': {'type': 'array', 'items': {'type': 'string'}, 'default': []},
                        'aggregates': {'type': 'array', 'items': {'type': 'string'}, 'default': []},
                        'limit': {'type': 'integer', 'minimum': 1, 'maximum': 1000, 'default': 100},
                        'order': {'type': 'string',
                                  'description': "Sort the groups, e.g. 'amount_total:sum desc'."},
                    },
                    'required': ['model'],
                },
                'annotations': read_only,
            },
        ]
        if creatable:
            tools.append({
                'name': 'create_record',
                'title': 'Create a record',
                'description': 'Create one record. values maps field names to values. Returns the new '
                               "record's id and main fields.",
                'inputSchema': {
                    'type': 'object',
                    'properties': {'model': model_prop(creatable), 'values': {'type': 'object'}},
                    'required': ['model', 'values'],
                },
                'annotations': {'readOnlyHint': False, 'destructiveHint': False,
                                'idempotentHint': False, 'openWorldHint': False},
            })
        if writable:
            tools.append({
                'name': 'update_records',
                'title': 'Update records',
                'description': 'Set the same field values on one or more records.',
                'inputSchema': {
                    'type': 'object',
                    'properties': {'model': model_prop(writable), 'ids': ids_prop,
                                   'values': {'type': 'object'}},
                    'required': ['model', 'ids', 'values'],
                },
                'annotations': {'readOnlyHint': False, 'destructiveHint': True,
                                'idempotentHint': True, 'openWorldHint': False},
            })
        if deletable:
            tools.append({
                'name': 'delete_records',
                'title': 'Delete records',
                'description': 'Permanently delete records. Always confirm with the user first.',
                'inputSchema': {
                    'type': 'object',
                    'properties': {'model': model_prop(deletable), 'ids': ids_prop},
                    'required': ['model', 'ids'],
                },
                'annotations': {'readOnlyHint': False, 'destructiveHint': True,
                                'idempotentHint': True, 'openWorldHint': False},
            })
        if actionable:
            tools.append({
                'name': 'run_action',
                'title': 'Run an action',
                'description': 'Run one of the actions an administrator allowed on a model (see '
                               'list_models), e.g. confirming an order, on the given records.',
                'inputSchema': {
                    'type': 'object',
                    'properties': {'model': model_prop(actionable), 'ids': ids_prop,
                                   'action': {'type': 'string', 'description': 'Action (method) name.'}},
                    'required': ['model', 'ids', 'action'],
                },
                'annotations': {'readOnlyHint': False, 'destructiveHint': True,
                                'idempotentHint': False, 'openWorldHint': False},
            })
        return tools

    @api.model
    def _mcp_call_tool(self, name, arguments):
        """Run a tool; returns an MCP CallToolResult."""
        handler = {
            'list_models': self._tool_list_models,
            'describe_model': self._tool_describe_model,
            'search_records': self._tool_search_records,
            'read_records': self._tool_read_records,
            'count_records': self._tool_count_records,
            'aggregate_records': self._tool_aggregate_records,
            'create_record': self._tool_create_record,
            'update_records': self._tool_update_records,
            'delete_records': self._tool_delete_records,
            'run_action': self._tool_run_action,
        }.get(name)
        if not handler:
            return self._mcp_error_result("Unknown tool: %s" % name)
        if not isinstance(arguments, dict):
            return self._mcp_error_result("Tool arguments must be an object.")
        try:
            with self.env.cr.savepoint():
                data = handler(**self._mcp_known_args(handler, arguments))
                self.env.flush_all()
        except McpToolError as e:
            self.env.invalidate_all()
            return self._mcp_error_result(str(e))
        except (AccessError, MissingError, UserError, ValidationError) as e:
            self.env.invalidate_all()
            return self._mcp_error_result('%s: %s' % (type(e).__name__, e.args[0] if e.args else e))
        except psycopg2.IntegrityError as e:
            self.env.invalidate_all()
            diag = getattr(e, 'diag', None)
            detail = (diag and (diag.constraint_name or diag.message_primary)) or str(e).splitlines()[0]
            return self._mcp_error_result(
                'Odoo refused the change: it breaks a database rule (%s). Check required fields and '
                'unique values with describe_model.' % detail)
        except (ValueError, TypeError, KeyError) as e:
            self.env.invalidate_all()
            return self._mcp_error_result('Invalid request: %s' % e)
        except Exception as e:  # noqa: BLE001 - report every failure to the client, never a traceback
            self.env.invalidate_all()
            _logger.exception("MCP tool %s failed", name)
            return self._mcp_error_result('Odoo could not complete %s (%s).' % (name, type(e).__name__))
        text = json.dumps(data, ensure_ascii=False, default=str)
        if len(text) > MAX_OUTPUT:
            return self._mcp_error_result(
                'The result is too large (%d characters). Ask for fewer records or fields, or use '
                'count_records / aggregate_records.' % len(text))
        return {'content': [{'type': 'text', 'text': text}], 'structuredContent': data, 'isError': False}

    @staticmethod
    def _mcp_known_args(handler, arguments):
        params = inspect.signature(handler).parameters
        unknown = set(arguments) - set(params)
        if unknown:
            raise McpToolError('Unknown argument(s): %s' % ', '.join(sorted(unknown)))
        missing = [n for n, p in params.items() if p.default is inspect.Parameter.empty and n not in arguments]
        if missing:
            raise McpToolError('Missing argument(s): %s' % ', '.join(missing))
        return arguments

    @staticmethod
    def _mcp_error_result(message):
        return {'content': [{'type': 'text', 'text': message}], 'isError': True}

    # ════════════════════════════════════════════════════════════════
    # Tools
    # ════════════════════════════════════════════════════════════════
    def _tool_list_models(self):
        result = []
        for model_name in self._mcp_models_for('read'):
            config = self._mcp_config(model_name)
            Model = self.env[model_name]
            can = ['read']
            for op, flag in (('create', 'allow_create'), ('write', 'allow_write'), ('delete', 'allow_delete')):
                if config[flag] and Model.has_access('unlink' if op == 'delete' else op):
                    can.append(op)
            entry = {'model': model_name, 'name': config.model_label, 'can': can}
            if config.description:
                entry['notes'] = config.description
            if config.method_ids:
                entry['actions'] = [
                    {'action': m.name, 'description': m.description or ''} for m in config.method_ids]
            result.append(entry)
        return {'models': result}

    def _tool_describe_model(self, model):
        Model, config = self._mcp_model(model, 'read')
        info = Model.fields_get(attributes=[
            'string', 'type', 'required', 'readonly', 'relation', 'selection', 'help', 'store'])
        hidden = config._mcp_hidden_fields()
        result = []
        for fname, attrs in sorted(info.items()):
            if fname in hidden or is_sensitive_field(fname):
                continue
            entry = {'name': fname, 'label': attrs.get('string'), 'type': attrs.get('type')}
            if attrs.get('required'):
                entry['required'] = True
            if attrs.get('readonly'):
                entry['readonly'] = True
            if not attrs.get('store'):
                entry['stored'] = False
            if attrs.get('relation'):
                entry['relation'] = attrs['relation']
            if attrs.get('selection'):
                entry['selection'] = [[k, v] for k, v in attrs['selection']]
            if attrs.get('help'):
                entry['help'] = attrs['help'][:300]
            result.append(entry)
        out = {'model': model, 'name': config.model_label, 'fields': result}
        if config.description:
            out['notes'] = config.description
        return out

    def _tool_search_records(self, model, domain=None, fields=None, limit=DEFAULT_LIMIT, offset=0, order=None):
        Model, config = self._mcp_model(model, 'read')
        domain = self._mcp_domain(Model, config, domain)
        limit = self._mcp_limit(limit)
        offset = max(int(offset or 0), 0)
        order = self._mcp_order(Model, order)
        field_names = self._mcp_read_fields(Model, config, fields)
        records = Model.search(domain, limit=limit, offset=offset, order=order)
        total = Model.search_count(domain) if (len(records) == limit or offset) else offset + len(records)
        return {
            'model': model,
            'total': total,
            'offset': offset,
            'count': len(records),
            'records': self._mcp_serialize(records, field_names),
        }

    def _tool_read_records(self, model, ids, fields=None):
        Model, config = self._mcp_model(model, 'read')
        records = Model.browse(self._mcp_ids(ids)).exists()
        field_names = self._mcp_read_fields(Model, config, fields)
        missing = sorted(set(self._mcp_ids(ids)) - set(records.ids))
        out = {'model': model, 'records': self._mcp_serialize(records, field_names)}
        if missing:
            out['missing_ids'] = missing
        return out

    def _tool_count_records(self, model, domain=None):
        Model, config = self._mcp_model(model, 'read')
        return {'model': model, 'count': Model.search_count(self._mcp_domain(Model, config, domain))}

    def _tool_aggregate_records(self, model, domain=None, groupby=None, aggregates=None, limit=100, order=None):
        Model, config = self._mcp_model(model, 'read')
        domain = self._mcp_domain(Model, config, domain)
        groupby = [self._mcp_groupby(Model, config, g) for g in (groupby or [])]
        aggs = ['__count'] + [self._mcp_aggregate(Model, config, a) for a in (aggregates or []) if a != '__count']
        limit = min(max(int(limit or 100), 1), 1000)
        if order:
            if not re.match(r'^[\w:.,\s]+$', order):
                raise McpToolError('Invalid order: %s' % order)
        rows = Model._read_group(domain, groupby, aggs, limit=limit, order=order or None)
        groups = []
        for row in rows:
            group = {}
            for spec, value in zip(groupby, row[:len(groupby)]):
                group[spec] = self._mcp_group_value(Model, spec, value)
            for spec, value in zip(aggs, row[len(groupby):]):
                group['count' if spec == '__count' else spec] = self._mcp_json_value(value)
            groups.append(group)
        return {'model': model, 'groupby': groupby, 'groups': groups, 'group_count': len(groups)}

    def _tool_create_record(self, model, values):
        Model, config = self._mcp_model(model, 'create')
        vals = self._mcp_values(Model, config, values)
        record = Model.create(vals)
        return {
            'model': model, 'id': record.id, 'created': True,
            'record': self._mcp_serialize(record, self._mcp_read_fields(Model, config, None))[0],
        }

    def _tool_update_records(self, model, ids, values):
        Model, config = self._mcp_model(model, 'write')
        records = Model.browse(self._mcp_ids(ids))
        self._mcp_check_exist(records)
        vals = self._mcp_values(Model, config, values)
        records.write(vals)
        return {
            'model': model, 'updated_ids': records.ids,
            'records': self._mcp_serialize(records, ['display_name'] + [f for f in vals if f in Model._fields]),
        }

    def _tool_delete_records(self, model, ids):
        Model, config = self._mcp_model(model, 'delete')
        records = Model.browse(self._mcp_ids(ids))
        self._mcp_check_exist(records)
        names = [{'id': r.id, 'name': r.display_name} for r in records]
        records.unlink()
        return {'model': model, 'deleted': names}

    def _tool_run_action(self, model, ids, action):
        Model, config = self._mcp_model(model, 'read')
        method = config.method_ids.filtered(lambda m: m.name == action)
        if not method:
            allowed = ', '.join(config.method_ids.mapped('name')) or 'none'
            raise McpToolError('Action %s is not allowed on %s (allowed: %s).' % (action, model, allowed))
        records = Model.browse(self._mcp_ids(ids))
        self._mcp_check_exist(records)
        func = get_public_method(records, action)
        result = func(records)
        out = {'model': model, 'action': action, 'ids': records.ids, 'done': True}
        if isinstance(result, dict) and result.get('type', '').startswith('ir.actions'):
            out['done'] = result.get('type') not in ('ir.actions.act_window',)
            out['opened'] = {k: result.get(k) for k in ('type', 'name', 'res_model', 'res_id') if result.get(k)}
            if not out['done']:
                out['note'] = ('This action opens a screen for the user to complete (%s); finish it in '
                               'Odoo.' % (result.get('name') or result.get('res_model')))
        elif result not in (None, True, False):
            out['result'] = self._mcp_json_value(result)
        records.invalidate_recordset()
        out['records'] = self._mcp_serialize(records.exists(), ['display_name'])
        return out

    # ════════════════════════════════════════════════════════════════
    # Access and validation
    # ════════════════════════════════════════════════════════════════
    def _mcp_config(self, model_name):
        return self.env['mcp.model']._mcp_get(model_name)

    def _mcp_models_for(self, operation):
        """Exposed model names the user may use for an operation."""
        configs = self.env['mcp.model'].sudo().search([])
        flag = {'create': 'allow_create', 'write': 'allow_write', 'delete': 'allow_delete'}.get(operation)
        names = []
        for config in configs:
            if config.model not in self.env or (flag and not config[flag]):
                continue
            if self.env[config.model].has_access('unlink' if operation == 'delete' else operation):
                names.append(config.model)
        return names

    def _mcp_model(self, model_name, operation):
        config = self._mcp_config(model_name) if isinstance(model_name, str) else None
        if not config or model_name not in self.env:
            raise McpToolError('%s is not available. Call list_models to see the models you can use.' % model_name)
        flag = {'create': 'allow_create', 'write': 'allow_write', 'delete': 'allow_delete'}.get(operation)
        if flag and not config[flag]:
            raise McpToolError('%s records can\'t be %s through this connection.' % (
                model_name, {'create': 'created', 'write': 'changed', 'delete': 'deleted'}[operation]))
        Model = self.env[model_name]
        if not Model.has_access('unlink' if operation == 'delete' else operation):
            raise McpToolError('You are not allowed to %s %s records.' % (
                'delete' if operation == 'delete' else operation, model_name))
        return Model, config

    def _mcp_max_records(self):
        try:
            value = int(self.env['ir.config_parameter'].sudo().get_param(
                'mcp_server.max_records', DEFAULT_MAX_RECORDS))
        except ValueError:
            value = DEFAULT_MAX_RECORDS
        return max(value, 1)

    def _mcp_limit(self, limit):
        try:
            limit = int(limit or DEFAULT_LIMIT)
        except (TypeError, ValueError):
            raise McpToolError('limit must be a number.')
        return min(max(limit, 1), self._mcp_max_records())

    @staticmethod
    def _mcp_ids(ids):
        if not isinstance(ids, list) or not ids:
            raise McpToolError('ids must be a non-empty list of record ids.')
        if len(ids) > MAX_IDS:
            raise McpToolError('At most %d ids at a time.' % MAX_IDS)
        try:
            return [int(i) for i in ids]
        except (TypeError, ValueError):
            raise McpToolError('ids must be whole numbers.')

    @staticmethod
    def _mcp_check_exist(records):
        missing = set(records.ids) - set(records.exists().ids)
        if missing:
            raise McpToolError('No %s records with id %s.' % (records._name, ', '.join(map(str, sorted(missing)))))

    def _mcp_field_ok(self, Model, config, fname, operation='read'):
        """The field object when the user may use it here, else raise."""
        field = Model._fields.get(fname)
        hidden = config._mcp_hidden_fields() if config and config.model == Model._name else set()
        if (not field or fname in hidden or is_sensitive_field(fname)
                or not Model._has_field_access(field, operation)):
            raise McpToolError('%s has no field %s you can use. Call describe_model to see its fields.'
                               % (Model._name, fname))
        return field

    def _mcp_read_fields(self, Model, config, requested):
        if requested:
            if not isinstance(requested, list):
                raise McpToolError('fields must be a list of field names.')
            names = []
            for fname in requested:
                if fname == 'id':
                    continue
                self._mcp_field_ok(Model, config, fname)
                names.append(fname)
            return names or ['display_name']
        hidden = config._mcp_hidden_fields()
        names = ['display_name']
        for fname, field in Model._fields.items():
            if (fname in ('id', 'display_name') or fname in hidden or is_sensitive_field(fname)
                    or field.type in NOISY_TYPES or fname.startswith(NOISY_PREFIXES)
                    or not field.store or not Model._has_field_access(field, 'read')):
                continue
            names.append(fname)
        return names

    def _mcp_order(self, Model, order):
        if not order:
            return None
        if not isinstance(order, str) or not ORDER_RE.match(order):
            raise McpToolError("Invalid order: use 'field', 'field desc' or 'field1 desc, field2'.")
        for part in order.split(','):
            self._mcp_field_ok(Model, self._mcp_config(Model._name), part.split()[0])
        return order

    def _mcp_domain(self, Model, config, domain):
        if not domain:
            return []
        if isinstance(domain, str):
            try:
                domain = json.loads(domain)
            except ValueError:
                raise McpToolError('domain must be a JSON list.')
        if not isinstance(domain, list):
            raise McpToolError('domain must be a list.')
        return self._mcp_check_domain(Model, config, domain)

    def _mcp_check_domain(self, Model, config, domain):
        result = []
        for item in domain:
            if isinstance(item, str):
                if item not in DOMAIN_OPERATORS:
                    raise McpToolError("Unknown domain operator %r (use '&', '|' or '!')." % item)
                result.append(item)
                continue
            if not isinstance(item, (list, tuple)) or len(item) != 3 or not isinstance(item[0], str):
                raise McpToolError('Each domain condition must be [field, operator, value]: %s' % (item,))
            path, operator, value = item
            if not isinstance(operator, str):
                raise McpToolError('Invalid operator in %s' % (item,))
            field, comodel = self._mcp_walk_path(Model, config, path)
            if operator in ('any', 'not any', 'any!', 'not any!'):
                if not comodel:
                    raise McpToolError('%s is not a relational field.' % path)
                value = self._mcp_check_domain(comodel, self._mcp_config(comodel._name), value or [])
            else:
                value = self._mcp_convert_dates(field, value)
            result.append([path, operator, value])
        return result

    def _mcp_walk_path(self, Model, config, path):
        """Check every step of a dotted field path; returns (last field, its comodel or None)."""
        current, current_config, field = Model, config, None
        parts = path.split('.')
        for i, part in enumerate(parts):
            if part == 'id' and i == len(parts) - 1:
                return current._fields['id'], None
            field = self._mcp_field_ok(current, current_config, part)
            comodel = self.env[field.comodel_name] if field.relational else None
            if i < len(parts) - 1:
                if comodel is None:
                    raise McpToolError('%s: %s is not a relational field.' % (path, part))
                current, current_config = comodel, self._mcp_config(comodel._name)
            else:
                return field, comodel
        return field, None

    def _mcp_groupby(self, Model, config, spec):
        if not isinstance(spec, str):
            raise McpToolError('groupby entries must be strings.')
        fname, _, granularity = spec.partition(':')
        field = self._mcp_field_ok(Model, config, fname)
        if granularity and (field.type not in ('date', 'datetime') or granularity not in GROUPBY_GRANULARITIES):
            raise McpToolError('Invalid groupby %s: dates take :day, :week, :month, :quarter or :year.' % spec)
        if field.type in ('date', 'datetime') and not granularity:
            spec = '%s:day' % fname
        if not field.store or field.type in ('one2many', 'binary', 'html', 'text'):
            raise McpToolError("Can't group by %s." % fname)
        return spec

    def _mcp_aggregate(self, Model, config, spec):
        if not isinstance(spec, str) or ':' not in spec:
            raise McpToolError("Aggregates look like 'field:sum'.")
        fname, _, func = spec.partition(':')
        field = self._mcp_field_ok(Model, config, fname)
        if func not in AGGREGATES:
            raise McpToolError('Unknown aggregate %s (use %s).' % (func, ', '.join(sorted(AGGREGATES))))
        if not field.store:
            raise McpToolError("Can't total %s: it isn't stored." % fname)
        return spec

    def _mcp_values(self, Model, config, values):
        if not isinstance(values, dict) or not values:
            raise McpToolError('values must be an object mapping field names to values.')
        vals = {}
        for fname, value in values.items():
            if fname == 'id':
                raise McpToolError("Can't set id.")
            field = self._mcp_field_ok(Model, config, fname, 'write')
            if field.type == 'many2one':
                if isinstance(value, dict):
                    value = value.get('id')
                if isinstance(value, list) and value:
                    value = value[0]
                value = int(value) if value else False
            elif field.type in ('one2many', 'many2many'):
                if isinstance(value, list) and all(isinstance(v, int) for v in value):
                    if field.type == 'one2many':
                        raise McpToolError('%s lists other records; edit those records instead.' % fname)
                    value = [Command.set(value)]
                elif value in (False, None):
                    value = [Command.clear()] if field.type == 'many2many' else []
                elif not isinstance(value, list):
                    raise McpToolError('%s takes a list of ids.' % fname)
            elif field.type in ('date', 'datetime'):
                value = self._mcp_convert_dates(field, value)
            vals[fname] = value
        return vals

    # ════════════════════════════════════════════════════════════════
    # Dates and values
    # ════════════════════════════════════════════════════════════════
    def _mcp_tz(self):
        try:
            return pytz.timezone(self.env.context.get('tz') or self.env.user.tz or 'UTC')
        except pytz.UnknownTimeZoneError:
            return pytz.utc

    def _mcp_convert_dates(self, field, value):
        """dd/mm/yyyy (and dd/mm/yyyy HH:MM in the user's zone) to what Odoo stores."""
        if field is None or field.type not in ('date', 'datetime'):
            return value
        if isinstance(value, list):
            return [self._mcp_convert_dates(field, v) for v in value]
        if not isinstance(value, str):
            return value
        m_dt, m_d = DATETIME_RE.match(value), DATE_RE.match(value)
        if not (m_dt or m_d):
            return value
        try:
            if m_dt:
                d, mth, y, h, mi, s = m_dt.groups()
                local = datetime(int(y), int(mth), int(d), int(h), int(mi), int(s or 0))
            else:
                d, mth, y = m_d.groups()
                local = datetime(int(y), int(mth), int(d))
        except ValueError:
            raise McpToolError('%s is not a valid date (dd/mm/yyyy).' % value)
        if field.type == 'date':
            return fields.Date.to_string(local.date())
        utc = self._mcp_tz().localize(local).astimezone(pytz.utc).replace(tzinfo=None)
        return fields.Datetime.to_string(utc)

    def _mcp_format_datetime(self, value):
        utc = pytz.utc.localize(value) if value.tzinfo is None else value
        return utc.astimezone(self._mcp_tz()).strftime(DATETIME_FORMAT)

    def _mcp_json_value(self, value):
        if isinstance(value, models.BaseModel):
            return [{'id': r.id, 'name': r.display_name} for r in value]
        if isinstance(value, datetime):
            return self._mcp_format_datetime(value)
        if isinstance(value, date):
            return value.strftime(DATE_FORMAT)
        if isinstance(value, (str, int, float, bool)) or value is None:
            return value
        if isinstance(value, (list, tuple)):
            return [self._mcp_json_value(v) for v in value]
        if isinstance(value, dict):
            return {str(k): self._mcp_json_value(v) for k, v in value.items()}
        return str(value)

    def _mcp_group_value(self, Model, spec, value):
        fname, _, granularity = spec.partition(':')
        if isinstance(value, models.BaseModel):
            return {'id': value.id, 'name': value.display_name} if value else None
        if isinstance(value, (date, datetime)):
            day = value.date() if isinstance(value, datetime) else value
            if granularity == 'year':
                return day.strftime('%Y')
            if granularity == 'month':
                return day.strftime('%m/%Y')
            if granularity == 'quarter':
                return 'Q%d %d' % ((day.month - 1) // 3 + 1, day.year)
            if granularity == 'week':
                return 'Week of %s' % day.strftime(DATE_FORMAT)
            return day.strftime(DATE_FORMAT)
        if value is False and Model._fields[fname].type != 'boolean':
            return None
        return self._mcp_json_value(value)

    def _mcp_serialize(self, records, field_names):
        if not records:
            return []
        rows = records.with_context(bin_size=True).read(field_names)
        out = []
        for row in rows:
            item = {'id': row['id']}
            for fname in field_names:
                field = records._fields[fname]
                item[fname] = self._mcp_field_value(field, row.get(fname))
            out.append(item)
        return out

    def _mcp_field_value(self, field, value):
        ftype = field.type
        if value is False and ftype not in ('boolean', 'integer', 'float', 'monetary'):
            return None
        if ftype == 'many2one':
            return {'id': value[0], 'name': value[1]} if value else None
        if ftype in ('one2many', 'many2many'):
            ids = list(value or [])
            if len(ids) > MAX_X2MANY:
                return {'ids': ids[:MAX_X2MANY], 'total': len(ids)}
            return ids
        if ftype == 'date' and value:
            return fields.Date.to_date(value).strftime(DATE_FORMAT)
        if ftype == 'datetime' and value:
            return self._mcp_format_datetime(fields.Datetime.to_datetime(value))
        if ftype == 'binary':
            return '<file, %s>' % value if value else None
        if ftype == 'html' and value:
            value = html2plaintext(value)
        if isinstance(value, str) and len(value) > MAX_TEXT:
            return value[:MAX_TEXT] + '… [truncated, %d characters]' % len(value)
        return self._mcp_json_value(value)
