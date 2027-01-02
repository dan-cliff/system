# -*- coding: utf-8 -*-
"""The MCP endpoint (Streamable HTTP transport, JSON responses).

Every request carries an OAuth access token (see oauth.py). The request then
runs as the token's user, so Odoo's own access rights apply to every tool.
The server is stateless: no sessions, no server-sent events.
"""
import json
import logging
import re

from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)

PROTOCOL_VERSIONS = ('2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05')
MAX_BODY = 1024 * 1024  # 1 MB

# JSON-RPC error codes
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

CORS_HEADERS = [
    ('Access-Control-Allow-Origin', '*'),
    ('Access-Control-Allow-Methods', 'GET, POST, DELETE, OPTIONS'),
    ('Access-Control-Allow-Headers',
     'Authorization, Content-Type, Accept, Mcp-Protocol-Version, Mcp-Session-Id, Last-Event-ID'),
    ('Access-Control-Expose-Headers', 'WWW-Authenticate, Mcp-Session-Id, Mcp-Protocol-Version'),
    ('Access-Control-Max-Age', '86400'),
]


def base_url():
    return (request.env['ir.config_parameter'].sudo().get_param('web.base.url') or '').rstrip('/')


def json_response(data, status=200, headers=None):
    return request.make_json_response(data, headers=CORS_HEADERS + list(headers or []), status=status)


def bearer_token():
    header = request.httprequest.headers.get('Authorization') or ''
    match = re.match(r'^\s*bearer\s+(\S+)\s*$', header, re.IGNORECASE)
    return match.group(1) if match else None


def rpc_error(msg_id, code, message):
    return {'jsonrpc': '2.0', 'id': msg_id, 'error': {'code': code, 'message': message}}


def rpc_result(msg_id, result):
    return {'jsonrpc': '2.0', 'id': msg_id, 'result': result}


class McpController(http.Controller):

    @http.route('/mcp', type='http', auth='public', methods=['GET', 'POST', 'DELETE', 'OPTIONS'],
                csrf=False, save_session=False)
    def mcp(self, **kwargs):
        method = request.httprequest.method
        if method == 'OPTIONS':
            return request.make_response('', headers=CORS_HEADERS, status=204)

        user = request.env['mcp.oauth.token'].sudo()._authenticate(bearer_token())
        if not user:
            return self._unauthorized()

        if method != 'POST':
            # Stateless server: no event stream to open (GET) and no session to end (DELETE).
            return request.make_response('', headers=CORS_HEADERS + [('Allow', 'POST, OPTIONS')], status=405)

        version = request.httprequest.headers.get('Mcp-Protocol-Version')
        if version and version not in PROTOCOL_VERSIONS:
            return json_response(rpc_error(None, INVALID_REQUEST, 'Unsupported MCP-Protocol-Version: %s' % version),
                                 status=400)

        raw = request.httprequest.get_data(cache=False, as_text=False)
        if len(raw) > MAX_BODY:
            return json_response(rpc_error(None, INVALID_REQUEST, 'Request too large.'), status=413)
        try:
            payload = json.loads(raw or b'null')
        except ValueError:
            return json_response(rpc_error(None, PARSE_ERROR, 'Parse error: the body is not JSON.'), status=400)

        # Run as the connected user, in their language, time zone and companies.
        ctx = dict(user.with_user(user).context_get())
        ctx['allowed_company_ids'] = (user.company_id | user.company_ids).ids
        request.update_env(user=user.id, context=ctx)
        server = request.env['mcp.server']

        if isinstance(payload, list):  # JSON-RPC batch (older protocol versions)
            if not payload:
                return json_response(rpc_error(None, INVALID_REQUEST, 'Empty batch.'), status=400)
            replies = [r for r in (self._handle(server, m) for m in payload) if r is not None]
            return json_response(replies) if replies else self._accepted()
        reply = self._handle(server, payload)
        return json_response(reply) if reply is not None else self._accepted()

    # ── helpers ──────────────────────────────────────────────────────
    def _unauthorized(self):
        metadata = base_url() + '/.well-known/oauth-protected-resource'
        challenge = 'Bearer realm="odoo", resource_metadata="%s", scope="odoo"' % metadata
        if bearer_token():
            challenge += ', error="invalid_token", error_description="The access token is invalid or expired."'
        return json_response(
            {'error': 'invalid_token', 'error_description': 'Sign in to Odoo to use this MCP server.'},
            status=401, headers=[('WWW-Authenticate', challenge)])

    def _accepted(self):
        return request.make_response('', headers=CORS_HEADERS, status=202)

    def _handle(self, server, message):
        """One JSON-RPC message; returns the reply, or None for notifications and responses."""
        if not isinstance(message, dict) or message.get('jsonrpc') != '2.0':
            return rpc_error(message.get('id') if isinstance(message, dict) else None,
                             INVALID_REQUEST, 'Invalid JSON-RPC 2.0 message.')
        if 'method' not in message:
            return None  # a response to a request we never send
        msg_id = message.get('id')
        is_notification = 'id' not in message
        method = message['method']
        params = message.get('params') or {}
        if not isinstance(params, dict):
            return None if is_notification else rpc_error(msg_id, INVALID_PARAMS, 'params must be an object.')
        try:
            result = self._dispatch(server, method, params)
        except _RpcError as e:
            return None if is_notification else rpc_error(msg_id, e.code, e.message)
        except Exception:  # noqa: BLE001
            _logger.exception("MCP request %s failed", method)
            return None if is_notification else rpc_error(msg_id, INTERNAL_ERROR, 'Internal error.')
        return None if is_notification else rpc_result(msg_id, result)

    def _dispatch(self, server, method, params):
        if method == 'initialize':
            requested = params.get('protocolVersion')
            return {
                'protocolVersion': requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                'capabilities': {'tools': {'listChanged': False}},
                'serverInfo': server._mcp_server_info(),
                'instructions': server._mcp_instructions(),
            }
        if method == 'ping':
            return {}
        if method.startswith('notifications/'):
            return {}
        if method == 'tools/list':
            return {'tools': server._mcp_tools()}
        if method == 'tools/call':
            name = params.get('name')
            if not isinstance(name, str):
                raise _RpcError(INVALID_PARAMS, 'tools/call needs a tool name.')
            return server._mcp_call_tool(name, params.get('arguments') or {})
        if method in ('resources/list', 'resources/templates/list'):
            return {'resources' if method == 'resources/list' else 'resourceTemplates': []}
        if method == 'prompts/list':
            return {'prompts': []}
        raise _RpcError(METHOD_NOT_FOUND, 'Method not found: %s' % method)


class _RpcError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message
