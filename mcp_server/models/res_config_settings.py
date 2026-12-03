# -*- coding: utf-8 -*-
from odoo import api, fields, models

from .mcp_oauth import DEFAULT_ACCESS_HOURS, DEFAULT_REDIRECT_HOSTS, DEFAULT_REFRESH_DAYS
from .mcp_server import DEFAULT_MAX_RECORDS


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    mcp_server_url = fields.Char(string='MCP Server URL', compute='_compute_mcp_server_url')
    mcp_access_token_hours = fields.Integer(
        string='Access Token Lifetime (hours)', config_parameter='mcp_server.access_token_hours',
        default=DEFAULT_ACCESS_HOURS)
    mcp_refresh_token_days = fields.Integer(
        string='Stay Connected For (days)', config_parameter='mcp_server.refresh_token_days',
        default=DEFAULT_REFRESH_DAYS)
    mcp_max_records = fields.Integer(
        string='Most Records per Search', config_parameter='mcp_server.max_records',
        default=DEFAULT_MAX_RECORDS)
    mcp_allowed_redirect_hosts = fields.Char(
        string='Allowed Redirect Hosts', config_parameter='mcp_server.allowed_redirect_hosts',
        default=DEFAULT_REDIRECT_HOSTS)
    mcp_model_count = fields.Integer(compute='_compute_mcp_server_url')
    mcp_connection_count = fields.Integer(compute='_compute_mcp_server_url')

    @api.depends('company_id')
    def _compute_mcp_server_url(self):
        base = (self.env['ir.config_parameter'].sudo().get_param('web.base.url') or '').rstrip('/')
        model_count = self.env['mcp.model'].search_count([])
        connection_count = self.env['mcp.oauth.token'].search_count([])
        for rec in self:
            rec.mcp_server_url = base + '/mcp'
            rec.mcp_model_count = model_count
            rec.mcp_connection_count = connection_count

    def set_values(self):
        for name, minimum in (('mcp_access_token_hours', 1), ('mcp_refresh_token_days', 1), ('mcp_max_records', 1)):
            for rec in self:
                if rec[name] < minimum:
                    rec[name] = minimum
        return super().set_values()
