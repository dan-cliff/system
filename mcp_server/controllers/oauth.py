# -*- coding: utf-8 -*-
"""OAuth 2.1 authorization server for the MCP endpoint.

What MCP clients (claude.ai custom connectors, the Claude apps, Claude Code)
expect:

- Protected Resource Metadata (RFC 9728) and Authorization Server Metadata
  (RFC 8414) under /.well-known/;
- Dynamic Client Registration (RFC 7591);
- the authorization code flow with PKCE (S256 only), where the person signs
  in to Odoo as usual and approves the connection on a consent page;
- refresh tokens (rotated on every use) and token revocation (RFC 7009).
"""
import base64
import json
import logging
from urllib.parse import parse_qsl, quote, unquote_plus, urlencode, urlsplit, urlunsplit

from odoo import http
from odoo.http import request

from odoo.addons.mcp_server.models.mcp_oauth import SCOPE, pkce_matches
from .mcp import CORS_HEADERS, base_url, json_response

_logger = logging.getLogger(__name__)

NO_STORE = [('Cache-Control', 'no-store'), ('Pragma', 'no-cache')]
AUTH_METHODS = ('none', 'client_secret_post', 'client_secret_basic')
OAUTH_PARAMS = ('response_type', 'client_id', 'redirect_uri', 'state', 'scope',
                'code_challenge', 'code_challenge_method', 'resource')


def oauth_error(error, description, status=400, headers=None):
    return json_response({'error': error, 'error_description': description},
                         status=status, headers=NO_STORE + list(headers or []))


def add_query(url, params):
    parts = urlsplit(url)
    query = parse_qsl(parts.query, keep_blank_values=True) + [(k, v) for k, v in params.items() if v is not None]
    return urlunsplit(parts._replace(query=urlencode(query)))


class McpOauthController(http.Controller):

    # ── discovery ────────────────────────────────────────────────────
    @http.route(['/.well-known/oauth-protected-resource', '/.well-known/oauth-protected-resource/mcp'],
                type='http', auth='public', methods=['GET', 'OPTIONS'], csrf=False, save_session=False)
    def protected_resource_metadata(self, **kw):
        if request.httprequest.method == 'OPTIONS':
            return request.make_response('', headers=CORS_HEADERS, status=204)
        base = base_url()
        return json_response({
            'resource': base + '/mcp',
            'authorization_servers': [base],
            'scopes_supported': [SCOPE],
            'bearer_methods_supported': ['header'],
            'resource_name': 'Odoo',
        })

    @http.route(['/.well-known/oauth-authorization-server', '/.well-known/oauth-authorization-server/mcp'],
                type='http', auth='public', methods=['GET', 'OPTIONS'], csrf=False, save_session=False)
    def authorization_server_metadata(self, **kw):
        if request.httprequest.method == 'OPTIONS':
            return request.make_response('', headers=CORS_HEADERS, status=204)
        base = base_url()
        return json_response({
            'issuer': base,
            'authorization_endpoint': base + '/mcp/oauth/authorize',
            'token_endpoint': base + '/mcp/oauth/token',
            'registration_endpoint': base + '/mcp/oauth/register',
            'revocation_endpoint': base + '/mcp/oauth/revoke',
            'response_types_supported': ['code'],
            'response_modes_supported': ['query'],
            'grant_types_supported': ['authorization_code', 'refresh_token'],
            'code_challenge_methods_supported': ['S256'],
            'token_endpoint_auth_methods_supported': list(AUTH_METHODS),
            'revocation_endpoint_auth_methods_supported': list(AUTH_METHODS),
            'scopes_supported': [SCOPE],
            'authorization_response_iss_parameter_supported': True,
        })

    # ── dynamic client registration ──────────────────────────────────
    @http.route('/mcp/oauth/register', type='http', auth='public', methods=['POST', 'OPTIONS'],
                csrf=False, save_session=False)
    def register(self, **kw):
        if request.httprequest.method == 'OPTIONS':
            return request.make_response('', headers=CORS_HEADERS, status=204)
        try:
            data = json.loads(request.httprequest.get_data(as_text=True) or '{}')
        except ValueError:
            return oauth_error('invalid_client_metadata', 'The body must be JSON.')
        if not isinstance(data, dict):
            return oauth_error('invalid_client_metadata', 'The body must be a JSON object.')
        uris = data.get('redirect_uris')
        if not isinstance(uris, list) or not uris or not all(isinstance(u, str) for u in uris) or len(uris) > 10:
            return oauth_error('invalid_redirect_uri', 'redirect_uris must list 1 to 10 URLs.')
        Client = request.env['mcp.oauth.client'].sudo()
        for uri in uris:
            problem = Client._redirect_uri_problem(uri)
            if problem:
                return oauth_error('invalid_redirect_uri', problem)
        auth_method = data.get('token_endpoint_auth_method') or 'none'
        if auth_method not in AUTH_METHODS:
            return oauth_error('invalid_client_metadata',
                               'token_endpoint_auth_method must be one of %s.' % ', '.join(AUTH_METHODS))
        grant_types = data.get('grant_types') or ['authorization_code', 'refresh_token']
        if not set(grant_types) <= {'authorization_code', 'refresh_token'}:
            return oauth_error('invalid_client_metadata', 'Only authorization_code and refresh_token are supported.')
        name = data.get('client_name') if isinstance(data.get('client_name'), str) else None
        client, secret = Client._mcp_register(name, uris, auth_method)
        body = {
            'client_id': client.client_id,
            'client_id_issued_at': int(client.create_date.timestamp()),
            'client_name': client.name,
            'redirect_uris': uris,
            'grant_types': ['authorization_code', 'refresh_token'],
            'response_types': ['code'],
            'token_endpoint_auth_method': auth_method,
            'scope': SCOPE,
        }
        if secret:
            body.update({'client_secret': secret, 'client_secret_expires_at': 0})
        return json_response(body, status=201, headers=NO_STORE)

    # ── authorization (consent) ──────────────────────────────────────
    @http.route('/mcp/oauth/authorize', type='http', auth='public', methods=['GET'], save_session=True)
    def authorize(self, **kw):
        params = {k: kw.get(k) for k in OAUTH_PARAMS}
        client, problem = self._check_client_redirect(params)
        if problem:
            return self._error_page(problem)
        error = self._check_request(params)
        if error:
            return self._redirect_error(params, *error)

        if request.env.user._is_public():
            target = request.httprequest.full_path
            return request.redirect('/web/login?redirect=%s' % quote(target, safe=''))

        user = request.env.user
        if not user._mcp_may_connect():
            return self._error_page(request.env._(
                "Your Odoo user isn't allowed to connect MCP clients such as Claude. Ask an "
                "administrator to give you the MCP Server: User permission."))

        can_change = bool(request.env['mcp.server']._mcp_models_for('create')
                          or request.env['mcp.server']._mcp_models_for('write')
                          or request.env['mcp.server']._mcp_models_for('delete'))
        values = {
            'client_name': client.name,
            'redirect_host': urlsplit(params['redirect_uri']).hostname,
            'user': user,
            'company_name': user.company_id.name,
            'can_change': can_change,
            'params': {k: v for k, v in params.items() if v},
            'csrf_token': request.csrf_token(),
        }
        response = request.render('mcp_server.oauth_consent', values)
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Content-Security-Policy'] = "frame-ancestors 'none'"
        response.headers['Cache-Control'] = 'no-store'
        return response

    @http.route('/mcp/oauth/authorize/decide', type='http', auth='user', methods=['POST'], csrf=True)
    def authorize_decide(self, decision=None, **kw):
        params = {k: kw.get(k) for k in OAUTH_PARAMS}
        client, problem = self._check_client_redirect(params)
        if problem:
            return self._error_page(problem)
        error = self._check_request(params)
        if error:
            return self._redirect_error(params, *error)
        if decision != 'allow':
            return self._redirect_error(params, 'access_denied', 'The user declined the connection.')
        user = request.env.user
        if not user._mcp_may_connect():
            return self._redirect_error(params, 'access_denied', 'This user may not connect MCP clients.')
        code = request.env['mcp.oauth.code'].sudo()._issue(
            client, user, params['redirect_uri'], params['code_challenge'], params.get('scope'), params.get('resource'))
        return request.redirect(add_query(params['redirect_uri'], {
            'code': code, 'state': params.get('state'), 'iss': base_url()}), local=False)

    # ── tokens ───────────────────────────────────────────────────────
    @http.route('/mcp/oauth/token', type='http', auth='public', methods=['POST', 'OPTIONS'],
                csrf=False, save_session=False)
    def token(self, **kw):
        if request.httprequest.method == 'OPTIONS':
            return request.make_response('', headers=CORS_HEADERS, status=204)
        form = request.httprequest.form
        client, error = self._authenticate_client(form)
        if error:
            return error
        grant = form.get('grant_type')
        if grant == 'authorization_code':
            code_rec = request.env['mcp.oauth.code'].sudo()._consume(form.get('code'))
            if not code_rec or code_rec.client_id != client:
                return oauth_error('invalid_grant', 'The authorization code is invalid, expired or already used.')
            if form.get('redirect_uri') and form.get('redirect_uri') != code_rec.redirect_uri:
                return oauth_error('invalid_grant', 'redirect_uri does not match the authorization request.')
            if not pkce_matches(form.get('code_verifier'), code_rec.code_challenge):
                return oauth_error('invalid_grant', 'The PKCE code_verifier does not match.')
            if not code_rec.user_id._mcp_may_connect():
                return oauth_error('invalid_grant', 'This user may no longer connect MCP clients.')
            body = request.env['mcp.oauth.token'].sudo()._issue_from_code(code_rec)
            return json_response(body, headers=NO_STORE)
        if grant == 'refresh_token':
            body = request.env['mcp.oauth.token'].sudo()._refresh(client, form.get('refresh_token'))
            if not body:
                return oauth_error('invalid_grant', 'The refresh token is invalid, expired or revoked.')
            return json_response(body, headers=NO_STORE)
        return oauth_error('unsupported_grant_type', 'Use authorization_code or refresh_token.')

    @http.route('/mcp/oauth/revoke', type='http', auth='public', methods=['POST', 'OPTIONS'],
                csrf=False, save_session=False)
    def revoke(self, **kw):
        if request.httprequest.method == 'OPTIONS':
            return request.make_response('', headers=CORS_HEADERS, status=204)
        form = request.httprequest.form
        client, error = self._authenticate_client(form)
        if error:
            return error
        if form.get('token'):
            request.env['mcp.oauth.token'].sudo()._revoke_raw(form['token'], client)
        return request.make_response('', headers=CORS_HEADERS + NO_STORE, status=200)

    # ── checks ───────────────────────────────────────────────────────
    def _check_client_redirect(self, params):
        """Errors that must NOT be sent back to the redirect URI (it can't be trusted yet)."""
        client = request.env['mcp.oauth.client'].sudo()._mcp_find(params.get('client_id'))
        if not client:
            return client, request.env._("This application isn't registered with Odoo. Try connecting again.")
        uri = params.get('redirect_uri')
        uris = client._redirect_uri_list()
        if not uri and len(uris) == 1:
            params['redirect_uri'] = uri = uris[0]
        if not uri or uri not in uris:
            return client, request.env._("The return address doesn't match this application's registration.")
        problem = client._redirect_uri_problem(uri)
        if problem:
            return client, problem
        return client, None

    def _check_request(self, params):
        if params.get('response_type') != 'code':
            return 'unsupported_response_type', 'Only response_type=code is supported.'
        if not params.get('code_challenge') or params.get('code_challenge_method') != 'S256':
            return 'invalid_request', 'PKCE with code_challenge_method=S256 is required.'
        scope = params.get('scope')
        if scope and SCOPE not in scope.split():
            return 'invalid_scope', 'The only scope is "%s".' % SCOPE
        resource = params.get('resource')
        if resource and resource.rstrip('/') not in (base_url() + '/mcp', base_url()):
            return 'invalid_target', 'Unknown resource: %s' % resource
        return None

    def _redirect_error(self, params, error, description):
        return request.redirect(add_query(params['redirect_uri'], {
            'error': error, 'error_description': description,
            'state': params.get('state'), 'iss': base_url()}), local=False)

    def _error_page(self, message):
        response = request.render('mcp_server.oauth_error', {'message': message})
        response.status_code = 400
        return response

    def _authenticate_client(self, form):
        """The calling client (by client_id, plus its secret when it has one)."""
        client_id, secret = form.get('client_id'), form.get('client_secret')
        header = request.httprequest.headers.get('Authorization') or ''
        if header.lower().startswith('basic '):
            try:
                decoded = base64.b64decode(header[6:].strip()).decode()
                basic_id, _, basic_secret = decoded.partition(':')
                client_id, secret = unquote_plus(basic_id), unquote_plus(basic_secret)
            except (ValueError, UnicodeDecodeError):
                return None, oauth_error('invalid_client', 'Malformed Basic authorization.', status=401)
        client = request.env['mcp.oauth.client'].sudo()._mcp_find(client_id)
        if not client or not client._check_secret(secret):
            return None, oauth_error('invalid_client', 'Unknown client or wrong client secret.', status=401,
                                     headers=[('WWW-Authenticate', 'Basic realm="odoo"')])
        return client, None
