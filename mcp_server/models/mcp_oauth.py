# -*- coding: utf-8 -*-
"""OAuth 2.1 records for the MCP server: registered clients, one-time
authorization codes and the connections (access + refresh tokens) they become.

Secrets are only ever stored as SHA-256 hashes; the raw values are shown to
the client once and never again.
"""
import base64
import hashlib
import hmac
import secrets
from datetime import timedelta
from urllib.parse import urlsplit

from odoo import api, fields, models
from odoo.exceptions import AccessError

CODE_LIFETIME = timedelta(minutes=5)
DEFAULT_ACCESS_HOURS = 1
DEFAULT_REFRESH_DAYS = 30
DEFAULT_REDIRECT_HOSTS = 'claude.ai, claude.com, localhost, 127.0.0.1'
LOCAL_HOSTS = {'localhost', '127.0.0.1', '::1', '[::1]'}
SCOPE = 'odoo'


def hash_secret(value):
    return hashlib.sha256((value or '').encode()).hexdigest()


def new_secret(prefix=''):
    return prefix + secrets.token_urlsafe(32)


def pkce_matches(verifier, challenge):
    if not verifier or not challenge or not 43 <= len(verifier) <= 128:
        return False
    digest = hashlib.sha256(verifier.encode('ascii', 'ignore')).digest()
    expected = base64.urlsafe_b64encode(digest).rstrip(b'=').decode()
    return hmac.compare_digest(expected, challenge)


class McpOauthClient(models.Model):
    _name = 'mcp.oauth.client'
    _description = 'MCP OAuth Client'
    _order = 'id desc'

    name = fields.Char(string='Client Name', required=True)
    client_id = fields.Char(string='Client ID', required=True, readonly=True, index=True, copy=False)
    client_secret_hash = fields.Char(readonly=True, copy=False, groups='base.group_system')
    auth_method = fields.Selection(
        [('none', 'Public (PKCE only)'),
         ('client_secret_post', 'Client Secret (form)'),
         ('client_secret_basic', 'Client Secret (HTTP Basic)')],
        string='Authentication', required=True, default='none', readonly=True)
    redirect_uris = fields.Text(string='Redirect URIs', required=True, readonly=True)
    active = fields.Boolean(default=True)
    token_ids = fields.One2many('mcp.oauth.token', 'client_id', string='Connections')
    token_count = fields.Integer(compute='_compute_token_count', string='Active Connections')

    _client_id_unique = models.Constraint('UNIQUE(client_id)', 'Client IDs must be unique.')

    @api.depends('token_ids')
    def _compute_token_count(self):
        counts = dict(self.env['mcp.oauth.token']._read_group(
            [('client_id', 'in', self.ids)], ['client_id'], ['__count']))
        for client in self:
            client.token_count = counts.get(client, 0)

    def _redirect_uri_list(self):
        self.ensure_one()
        return [uri.strip() for uri in (self.redirect_uris or '').splitlines() if uri.strip()]

    @api.model
    def _allowed_redirect_hosts(self):
        raw = self.env['ir.config_parameter'].sudo().get_param(
            'mcp_server.allowed_redirect_hosts', DEFAULT_REDIRECT_HOSTS)
        return {h.strip().lower() for h in (raw or '').split(',') if h.strip()}

    @api.model
    def _redirect_uri_problem(self, uri):
        """Why a redirect URI can't be used, or None when it is fine.

        HTTPS everywhere, plain HTTP only back to this computer (Claude Code
        and other desktop clients), and only to hosts the administrator
        allows (empty list = any host), so codes can't be sent elsewhere."""
        try:
            parts = urlsplit(uri)
        except ValueError:
            return self.env._("%(uri)s is not a valid URL.", uri=uri)
        host = (parts.hostname or '').lower()
        if parts.fragment or not host:
            return self.env._("%(uri)s is not a valid redirect URL.", uri=uri)
        if parts.scheme != 'https' and not (parts.scheme == 'http' and host in LOCAL_HOSTS):
            return self.env._("Redirect URLs must use HTTPS (or HTTP to localhost): %(uri)s", uri=uri)
        allowed = self._allowed_redirect_hosts()
        if allowed and not any(host == a or host.endswith('.' + a) for a in allowed):
            return self.env._(
                "%(host)s is not an allowed redirect host. An administrator can add it in "
                "Settings > MCP Server > Allowed Redirect Hosts.", host=host)
        return None

    @api.model
    def _mcp_register(self, name, redirect_uris, auth_method='none'):
        """Dynamic Client Registration (RFC 7591). Returns (client, raw secret or None)."""
        secret = new_secret() if auth_method != 'none' else None
        client = self.sudo().create({
            'name': (name or 'MCP client')[:120],
            'client_id': 'mcp_' + secrets.token_urlsafe(18),
            'client_secret_hash': hash_secret(secret) if secret else False,
            'auth_method': auth_method,
            'redirect_uris': '\n'.join(redirect_uris),
        })
        return client, secret

    @api.model
    def _mcp_find(self, client_id):
        if not client_id:
            return self.browse()
        return self.sudo().search([('client_id', '=', client_id)], limit=1)

    def _check_secret(self, secret):
        self.ensure_one()
        if self.auth_method == 'none':
            return True
        stored = self.sudo().client_secret_hash or ''
        return bool(secret) and hmac.compare_digest(stored, hash_secret(secret))

    def action_view_connections(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('mcp_server.action_mcp_oauth_token')
        action['domain'] = [('client_id', '=', self.id)]
        action['context'] = {'active_test': False}
        return action

    @api.model
    def _gc_unused_clients(self):
        """Forget registrations that never led to a connection within a week."""
        limit = fields.Datetime.now() - timedelta(days=7)
        unused = self.sudo().with_context(active_test=False).search([
            ('create_date', '<', limit), ('token_ids', '=', False)])
        unused.unlink()


class McpOauthCode(models.Model):
    _name = 'mcp.oauth.code'
    _description = 'MCP OAuth Authorization Code'
    _order = 'id desc'

    code_hash = fields.Char(required=True, index=True)
    client_id = fields.Many2one('mcp.oauth.client', required=True, ondelete='cascade')
    user_id = fields.Many2one('res.users', required=True, ondelete='cascade')
    redirect_uri = fields.Char(required=True)
    code_challenge = fields.Char(required=True)
    scope = fields.Char()
    resource = fields.Char()
    expires_at = fields.Datetime(required=True)
    used = fields.Boolean()

    @api.model
    def _issue(self, client, user, redirect_uri, code_challenge, scope, resource):
        code = new_secret()
        self.sudo().create({
            'code_hash': hash_secret(code),
            'client_id': client.id,
            'user_id': user.id,
            'redirect_uri': redirect_uri,
            'code_challenge': code_challenge,
            'scope': scope or SCOPE,
            'resource': resource or False,
            'expires_at': fields.Datetime.now() + CODE_LIFETIME,
        })
        return code

    @api.model
    def _consume(self, code):
        """The unexpired, unused code record, marked as used; or an empty recordset."""
        if not code:
            return self.browse()
        rec = self.sudo().search([('code_hash', '=', hash_secret(code))], limit=1)
        if not rec:
            return rec
        if rec.used:
            # A code presented twice was probably intercepted: revoke what it gave.
            self.env['mcp.oauth.token'].sudo().search([('code_id', '=', rec.id)]).write({'active': False})
            return self.browse()
        if rec.expires_at < fields.Datetime.now():
            return self.browse()
        rec.used = True
        return rec

    @api.model
    def _gc_expired(self):
        self.sudo().search([('expires_at', '<', fields.Datetime.now() - timedelta(days=1))]).unlink()


class McpOauthToken(models.Model):
    """One connection: an MCP client authorised by one user."""
    _name = 'mcp.oauth.token'
    _description = 'MCP Connection'
    _order = 'id desc'

    name = fields.Char(compute='_compute_name', store=True)
    active = fields.Boolean(default=True, string='Active', help="Unticked when the connection is revoked.")
    user_id = fields.Many2one('res.users', string='User', required=True, ondelete='cascade', index=True, readonly=True)
    client_id = fields.Many2one('mcp.oauth.client', string='Client', required=True, ondelete='cascade', readonly=True)
    code_id = fields.Many2one('mcp.oauth.code', ondelete='set null', readonly=True)
    scope = fields.Char(readonly=True)
    resource = fields.Char(readonly=True)
    access_hash = fields.Char(index=True, readonly=True, groups='base.group_system')
    refresh_hash = fields.Char(index=True, readonly=True, groups='base.group_system')
    access_expires_at = fields.Datetime(string='Access Expires', readonly=True)
    refresh_expires_at = fields.Datetime(string='Connection Expires', readonly=True)
    last_used_at = fields.Datetime(string='Last Used', readonly=True)

    @api.depends('client_id.name', 'user_id.name')
    def _compute_name(self):
        for rec in self:
            rec.name = '%s – %s' % (rec.client_id.name or '', rec.user_id.name or '')

    # ── issuing ──────────────────────────────────────────────────────
    def _lifetimes(self):
        icp = self.env['ir.config_parameter'].sudo()
        try:
            hours = int(icp.get_param('mcp_server.access_token_hours', DEFAULT_ACCESS_HOURS))
            days = int(icp.get_param('mcp_server.refresh_token_days', DEFAULT_REFRESH_DAYS))
        except ValueError:
            hours, days = DEFAULT_ACCESS_HOURS, DEFAULT_REFRESH_DAYS
        return timedelta(hours=max(hours, 1)), timedelta(days=max(days, 1))

    def _new_pair(self):
        """New access and refresh tokens; returns (values to write, token response)."""
        access_life, refresh_life = self._lifetimes()
        access, refresh = new_secret('odoo_mcp_'), new_secret('odoo_mcp_r_')
        now = fields.Datetime.now()
        vals = {
            'access_hash': hash_secret(access),
            'refresh_hash': hash_secret(refresh),
            'access_expires_at': now + access_life,
            'refresh_expires_at': now + refresh_life,
        }
        response = {
            'access_token': access,
            'token_type': 'Bearer',
            'expires_in': int(access_life.total_seconds()),
            'refresh_token': refresh,
        }
        return vals, response

    @api.model
    def _issue_from_code(self, code_rec):
        vals, response = self._new_pair()
        vals.update({
            'user_id': code_rec.user_id.id,
            'client_id': code_rec.client_id.id,
            'code_id': code_rec.id,
            'scope': code_rec.scope,
            'resource': code_rec.resource,
        })
        token = self.sudo().create(vals)
        response['scope'] = token.scope or SCOPE
        return response

    @api.model
    def _refresh(self, client, refresh_token):
        """Rotate a connection's tokens; returns the token response or None."""
        if not refresh_token:
            return None
        token = self.sudo().search([('refresh_hash', '=', hash_secret(refresh_token))], limit=1)
        if not token or token.client_id != client or token.refresh_expires_at < fields.Datetime.now():
            return None
        if not token.user_id._mcp_may_connect():
            token.active = False
            return None
        vals, response = self._new_pair()
        token.write(vals)
        response['scope'] = token.scope or SCOPE
        return response

    # ── using ────────────────────────────────────────────────────────
    @api.model
    def _authenticate(self, access_token):
        """The user behind a valid access token, or None."""
        if not access_token:
            return None
        token = self.sudo().search([('access_hash', '=', hash_secret(access_token))], limit=1)
        now = fields.Datetime.now()
        if not token or token.access_expires_at < now:
            return None
        user = token.user_id
        if not user._mcp_may_connect():
            return None
        # Throttled so busy sessions don't write on every call.
        if not token.last_used_at or token.last_used_at < now - timedelta(minutes=5):
            token.last_used_at = now
        return user

    @api.model
    def _revoke_raw(self, raw_token, client):
        """RFC 7009: revoke whichever token this is (access or refresh)."""
        h = hash_secret(raw_token)
        tokens = self.sudo().search(['|', ('access_hash', '=', h), ('refresh_hash', '=', h)])
        tokens.filtered(lambda t: t.client_id == client).write({'active': False})

    def action_revoke(self):
        for token in self:
            if token.user_id != self.env.user and not self.env.user.has_group('mcp_server.group_mcp_admin'):
                raise AccessError(self.env._("You can only revoke your own connections."))
        self.sudo().write({'active': False})
        # Like Odoo's own device "Log out": nothing to open, so the view reloads
        # (and the Preferences dialog closes).
        return True

    @api.model
    def _gc_expired(self):
        limit = fields.Datetime.now() - timedelta(days=30)
        self.sudo().with_context(active_test=False).search([
            '|', ('refresh_expires_at', '<', limit),
            '&', ('active', '=', False), ('write_date', '<', limit)]).unlink()


class ResUsers(models.Model):
    _inherit = 'res.users'

    mcp_token_ids = fields.One2many(
        'mcp.oauth.token', 'user_id', string='Claude Connections', readonly=True,
        groups='mcp_server.group_mcp_user')

    @property
    def SELF_READABLE_FIELDS(self):
        return super().SELF_READABLE_FIELDS + ['mcp_token_ids']

    def action_mcp_revoke_all(self):
        """Disconnect every MCP client of these users (their own, or any for administrators)."""
        is_admin = self.env.user.has_group('mcp_server.group_mcp_admin')
        if not is_admin and self != self.env.user:
            raise AccessError(self.env._("You can only disconnect your own connections."))
        self.env['mcp.oauth.token'].sudo().search([('user_id', 'in', self.ids)]).write({'active': False})
        return True

    def _mcp_may_connect(self):
        self.ensure_one()
        return bool(self.active and not self.share and self.has_group('mcp_server.group_mcp_user'))
