# -*- coding: utf-8 -*-
"""Which Odoo models Claude may use through the MCP server, and how."""
from odoo import api, fields, models
from odoo.exceptions import ValidationError

# Models that are never exposed, whatever an administrator picks: secrets,
# credentials, system configuration and the MCP server's own records.
BLOCKED_MODELS = {
    'ir.config_parameter', 'ir.cron', 'ir.rule', 'ir.model.access',
    'ir.module.module', 'ir.actions.server', 'ir.ui.view', 'ir.mail_server',
    'fetchmail.server', 'res.users.apikeys', 'res.users.apikeys.description',
    'res.users.identitycheck', 'res.users.log', 'auth_totp.device',
    'payment.provider', 'iot.node', 'iot.node.key',
}
BLOCKED_PREFIXES = ('mcp.', 'base.', 'bus.', 'auth.', 'auth_')

# Fields that never leave Odoo, on any model, whatever is configured.
SENSITIVE_FIELD_PARTS = ('password', 'secret', 'token', 'api_key', 'apikey', 'totp', 'signup_')


def is_sensitive_field(name):
    name = (name or '').lower()
    return any(part in name for part in SENSITIVE_FIELD_PARTS)


def is_blocked_model(model_name):
    return model_name in BLOCKED_MODELS or model_name.startswith(BLOCKED_PREFIXES)


class McpModel(models.Model):
    _name = 'mcp.model'
    _description = 'MCP Exposed Model'
    _order = 'sequence, id'
    _rec_name = 'model_id'

    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    model_id = fields.Many2one(
        'ir.model', string='Model', required=True, ondelete='cascade', index=True,
        domain=[('transient', '=', False), ('abstract', '=', False)])
    model = fields.Char(related='model_id.model', string='Technical Name', store=True, readonly=True, index=True)
    model_label = fields.Char(related='model_id.name', string='Model Name', readonly=True)
    description = fields.Text(
        string='Notes for Claude',
        help="Explain what these records are and how they are used here, e.g. "
             "\"Animals in the zoo; use species_id for the kind of animal\". "
             "Claude reads this before using the model.")
    allow_create = fields.Boolean(
        string='Create', help="Claude may create these records (if the user may).")
    allow_write = fields.Boolean(
        string='Edit', help="Claude may change these records (if the user may).")
    allow_delete = fields.Boolean(
        string='Delete', help="Claude may delete these records (if the user may).")
    hidden_field_ids = fields.Many2many(
        'ir.model.fields', 'mcp_model_hidden_field_rel', 'mcp_model_id', 'field_id',
        string='Hidden Fields', domain="[('model_id', '=', model_id)]",
        help="Fields Claude never sees, filters on or changes. Passwords, secrets "
             "and tokens are always hidden.")
    method_ids = fields.One2many('mcp.model.method', 'mcp_model_id', string='Actions')

    _model_unique = models.Constraint('UNIQUE(model_id)', 'This model is already exposed.')

    @api.constrains('model_id')
    def _check_model_allowed(self):
        for rec in self:
            if rec.model and is_blocked_model(rec.model):
                raise ValidationError(self.env._(
                    "%(model)s holds system settings or credentials and can't be exposed to MCP clients.",
                    model=rec.model))

    @api.model
    def _mcp_get(self, model_name):
        """The active configuration of a model, or an empty recordset."""
        if not model_name or is_blocked_model(model_name):
            return self.browse()
        return self.sudo().search([('model', '=', model_name)], limit=1)

    def _mcp_hidden_fields(self):
        self.ensure_one()
        return set(self.sudo().hidden_field_ids.mapped('name'))


class McpModelMethod(models.Model):
    _name = 'mcp.model.method'
    _description = 'MCP Allowed Action'
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    mcp_model_id = fields.Many2one('mcp.model', required=True, ondelete='cascade', index=True)
    name = fields.Char(
        string='Method', required=True,
        help="The Python method run on the selected records, e.g. action_confirm.")
    description = fields.Char(
        string='What It Does', help="Shown to Claude, e.g. \"Confirm a quotation into a sales order\".")

    _method_unique = models.Constraint('UNIQUE(mcp_model_id, name)', 'This action is already allowed.')

    @api.constrains('name', 'mcp_model_id')
    def _check_method(self):
        for rec in self:
            name = (rec.name or '').strip()
            model_name = rec.mcp_model_id.model
            if not name or name.startswith('_') or not name.isidentifier():
                raise ValidationError(self.env._("%(name)s is not a public method name.", name=rec.name))
            if model_name in self.env and not callable(getattr(self.env[model_name], name, None)):
                raise ValidationError(self.env._(
                    "%(model)s has no method called %(name)s.", model=model_name, name=name))
