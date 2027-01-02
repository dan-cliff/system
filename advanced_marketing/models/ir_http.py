import hashlib
import hmac
import re

from psycopg2.errors import ReadOnlySqlTransaction

from odoo import models, tools
from odoo.http import request

# Addresses in emails and texts sent by Odoo's own marketing apps. Those apps
# answer them while installed; once uninstalled nothing matches, and the links
# people still have in their inbox (unsubscribe above all) end up here.
OLD_LINK = re.compile(r'^/r/([A-Za-z0-9]+)(?:/(m|s)/(\d+))?/?$')
OLD_MAILING = re.compile(r'^/mailing/(\d+)/(unsubscribe|confirm_unsubscribe|unsubscribe_oneclick|view)/?$')
OLD_SMS = re.compile(r'^/sms/(\d+)/(?:unsubscribe/)?([\w-]+)/?$')
OLD_CARD = re.compile(r'^/cards/(?:[\w-]+-)?(\d+)/(card\.jpg|preview|redirect)/?$')


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    @classmethod
    def _serve_fallback(cls):
        return cls._marketing_serve_old_link(request.httprequest.path) or super()._serve_fallback()

    @classmethod
    def _marketing_serve_old_link(cls, path):
        # the path may start with a language, e.g. /en_AU/mailing/...
        path = re.sub(r'^/[a-z]{2}(_[A-Za-z]{2,4})?(?=/(r|mailing|sms|cards)/)', '', path)
        env = request.env(su=True)
        Trace = env['advanced.marketing.trace']
        if match := OLD_LINK.match(path):
            code, _kind, trace_id = match.groups()
            link = env['advanced.marketing.link'].with_context(active_test=False).search([('code', '=', code)], limit=1)
            if link:
                trace = trace_id and Trace.search(
                    [('legacy_id', '=', int(trace_id)), ('mailing_id.legacy_id', '!=', False)], limit=1)
                return request.redirect(f'/l/{link.code}{"/" + trace.token if trace else ""}', code=302)
        elif match := OLD_MAILING.match(path):
            mailing_id, action = int(match.group(1)), match.group(2)
            params = request.httprequest.values
            email, document_id = params.get('email') or '', params.get('document_id') or '0'
            if not document_id.isdigit() or not cls._marketing_check_old_token(
                    env, mailing_id, int(document_id), email, params.get('hash_token') or params.get('token') or ''):
                return None
            trace = cls._marketing_old_trace(env, mailing_id, int(document_id), email)
            if not trace:
                return None
            if action == 'unsubscribe_oneclick':
                if request.httprequest.method == 'POST':
                    cls._marketing_need_write(env)
                    trace.mailing_id._unsubscribe(trace)
                return request.make_response('', headers=[('Content-Type', 'text/plain')])
            page = 'view' if action == 'view' else 'preferences'
            return request.redirect(f'/marketing/{page}/{trace.token}', code=302)
        elif match := OLD_SMS.match(path):
            trace = Trace.search([('legacy_code', '=', match.group(2)),
                                  ('mailing_id.legacy_id', '=', int(match.group(1)))], limit=1)
            if trace:
                return request.redirect(f'/marketing/preferences/{trace.token}', code=302)
        elif match := OLD_CARD.match(path):
            share = env['advanced.marketing.card.share'].search([('legacy_id', '=', int(match.group(1)))], limit=1)
            if share:
                page = {'card.jpg': '/image.png', 'preview': '', 'redirect': '/go'}[match.group(2)]
                return request.redirect(f'/marketing/card/{share.token}{page}', code=302)
        return None

    @classmethod
    def _marketing_need_write(cls, env):
        """Addresses without a route are first served read-only; Odoo starts
        over with a normal transaction on this error."""
        if env.cr.readonly:
            raise ReadOnlySqlTransaction('unsubscribing needs to write')

    @classmethod
    def _marketing_check_old_token(cls, env, mailing_id, document_id, email, token):
        """Same signature as mailing.mailing._generate_mailing_recipient_token."""
        secret = env['ir.config_parameter'].get_param('database.secret') or ''
        expected = hmac.new(secret.encode(), repr((env.cr.dbname, mailing_id, document_id, email)).encode(),
                            hashlib.sha512).hexdigest()
        return hmac.compare_digest(expected, token)

    @classmethod
    def _marketing_old_trace(cls, env, mailing_id, document_id, email):
        Trace = env['advanced.marketing.trace']
        mailing = env['advanced.marketing.mailing'].with_context(active_test=False).search(
            [('legacy_id', '=', mailing_id)], limit=1)
        normalized = tools.email_normalize(email)
        if not mailing or not normalized:
            return Trace
        trace = Trace.search([('mailing_id', '=', mailing.id), ('email', '=', normalized)], limit=1)
        if trace:
            return trace
        cls._marketing_need_write(env)
        # the old message was cleaned up before the move: the signature proves who this is
        contact = env['advanced.marketing.contact'].search([('email_normalized', '=', normalized)], limit=1)
        return Trace.create({
            'mailing_id': mailing.id, 'email': normalized, 'recipient_name': contact.name or normalized,
            'res_model': contact._name, 'res_id': contact.id, 'state': 'sent', 'is_test': True})
