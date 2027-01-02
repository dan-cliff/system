import base64
from html import escape

from werkzeug.exceptions import NotFound

from odoo import _, fields, http
from odoo.http import request

PIXEL = base64.b64decode('R0lGODlhAQABAIAAANvf7wAAACH5BAEAAAAALAAAAAABAAEAAAICRAEAOw==')
# Programs that fetch a page to show a preview of it when it is shared.
PREVIEW_BOTS = ('facebookexternalhit', 'facebot', 'twitterbot', 'linkedinbot', 'whatsapp', 'slackbot',
                'telegrambot', 'pinterest', 'discordbot', 'skypeuripreview')
NO_INDEX = [('X-Robots-Tag', 'noindex, nofollow')]


class AdvancedMarketingController(http.Controller):

    # ------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------

    def _trace(self, token):
        trace = request.env['advanced.marketing.trace'].sudo().search([('token', '=', token)], limit=1)
        if not trace:
            raise NotFound()
        return trace

    def _share(self, token):
        share = request.env['advanced.marketing.card.share'].sudo().search([('token', '=', token)], limit=1)
        if not share or not share.card_id.active:
            raise NotFound()
        return share

    def _is_bot(self):
        return request.env['ir.http'].is_a_bot() or self._is_preview_bot()

    def _is_preview_bot(self):
        agent = (request.httprequest.user_agent.string or '').lower()
        return any(bot in agent for bot in PREVIEW_BOTS)

    def _page(self, template, values):
        return request.render(template, values, headers=NO_INDEX)

    # ------------------------------------------------------------
    # Links and opens
    # ------------------------------------------------------------

    @http.route(['/l/<string:code>', '/l/<string:code>/<string:token>'], type='http', auth='public',
                readonly=False, sitemap=False)
    def follow_link(self, code, token=None, **kwargs):
        link = request.env['advanced.marketing.link'].sudo().with_context(active_test=False).search(
            [('code', '=', code)], limit=1)
        if not link:
            raise NotFound()
        if request.httprequest.method != 'HEAD' and not self._is_bot():
            trace = token and request.env['advanced.marketing.trace'].sudo().search([('token', '=', token)], limit=1)
            link._register_click(trace, request.geoip.country_code)
        # not permanent: browsers would remember it and later clicks would not be counted
        return request.redirect(link._redirect_url(), code=302, local=False)

    @http.route('/marketing/t/<string:token>/open.gif', type='http', auth='public', readonly=False, sitemap=False)
    def track_open(self, token, **kwargs):
        request.env['advanced.marketing.trace'].sudo().search([('token', '=', token)], limit=1)._mark('opened')
        return request.make_response(PIXEL, headers=[
            ('Content-Type', 'image/gif'), ('Cache-Control', 'no-store, no-cache, max-age=0')])

    @http.route('/marketing/view/<string:token>', type='http', auth='public', readonly=False, sitemap=False)
    def view_email(self, token, **kwargs):
        trace = self._trace(token)
        mailing = trace.mailing_id
        if mailing.channel != 'email':
            raise NotFound()
        document = mailing._email_document(trace, mailing._tracked_body(), track_opens=False)
        return request.make_response(document, headers=[
            ('Content-Type', 'text/html; charset=utf-8'), *NO_INDEX,
            # nothing in an email needs scripts
            ('Content-Security-Policy', "script-src 'none'; object-src 'none'; form-action 'none'")])

    # ------------------------------------------------------------
    # Unsubscribing and preferences
    # ------------------------------------------------------------

    @http.route('/marketing/unsubscribe/<string:token>', type='http', auth='public', csrf=False, sitemap=False,
                readonly=False)
    def unsubscribe(self, token, **kwargs):
        """One click from the mail client (RFC 8058). Opening it in a browser
        shows the preferences: link scanners must not unsubscribe anyone."""
        trace = self._trace(token)
        if request.httprequest.method != 'POST':
            return request.redirect(f'/marketing/preferences/{trace.token}')
        trace.mailing_id._unsubscribe(trace)
        return request.make_response('', headers=[('Content-Type', 'text/plain')])

    def _preferences(self, trace, done=None):
        env = request.env(su=True)
        mailing = trace.mailing_id
        contact = env['advanced.marketing.contact'].browse(
            trace.res_id if trace.res_model == 'advanced.marketing.contact' else []).exists()
        joined = contact.subscription_ids.filtered(lambda s: not s.opt_out).list_id
        # lists this mailing went to are always shown, so people see what they are leaving
        used = mailing.list_ids | mailing.automation_id.list_ids
        public = env['advanced.marketing.list'].search(
            [('is_public', '=', True), ('company_id', '=', mailing.company_id.id)]) if contact else used
        if trace.channel == 'email':
            blocked = bool(env['mail.blacklist'].search_count([('email', '=', trace.email)], limit=1))
        else:
            blocked = bool(env['phone.blacklist'].search_count([('number', '=', trace.phone)], limit=1))
        return {
            'trace': trace, 'contact': contact, 'company': mailing.company_id,
            'address': trace.email if trace.channel == 'email' else trace.phone,
            'lists': (used & joined) | public if contact else env['advanced.marketing.list'],
            'joined': joined, 'blocked': blocked, 'done': done,
            'reasons': env['advanced.marketing.optout.reason'].search([]),
        }

    @http.route('/marketing/preferences/<string:token>', type='http', auth='public', methods=['GET', 'POST'],
                sitemap=False, readonly=False)
    def preferences(self, token, action=None, **post):
        trace = self._trace(token)
        done = None
        if request.httprequest.method == 'POST':
            env = request.env(su=True)
            reason_id = post.get('reason_id') or ''
            reason = env['advanced.marketing.optout.reason'].browse(
                int(reason_id) if reason_id.isdigit() else []).exists()
            feedback = (post.get('feedback') or '').strip()[:1000]
            values = self._preferences(trace)
            if action == 'unsubscribe':
                trace.mailing_id._unsubscribe(trace, reason, feedback)
                done = 'unsubscribed'
            elif action == 'block':
                trace.mailing_id._block_address(trace)
                trace._mark('unsubscribed')
                done = 'blocked'
            elif action == 'unblock':
                if trace.channel == 'email':
                    env['mail.blacklist']._remove(trace.email, message=_("Asked to receive marketing emails again."))
                else:
                    env['phone.blacklist']._remove([trace.phone],
                                                   message=_("Asked to receive marketing texts again."))
                done = 'saved'
            elif action == 'save' and values['contact']:
                wanted = {int(i) for i in request.httprequest.form.getlist('list_ids') if i.isdigit()}
                contact = values['contact']
                for mailing_list in values['lists']:
                    subscription = contact.subscription_ids.filtered(lambda s: s.list_id == mailing_list)
                    if mailing_list.id in wanted:
                        if subscription:
                            subscription.write({'opt_out': False, 'reason_id': False})
                        else:
                            mailing_list._subscribe(contact)
                    elif subscription and not subscription.opt_out:
                        subscription.write({'opt_out': True, 'reason_id': reason.id, 'feedback': feedback})
                        if mailing_list in trace.mailing_id.list_ids:
                            trace._mark('unsubscribed')
                done = 'saved'
        return self._page('advanced_marketing.preferences_page', self._preferences(trace, done))

    # ------------------------------------------------------------
    # Marketing cards
    # ------------------------------------------------------------

    @http.route('/marketing/card/<string:token>', type='http', auth='public', sitemap=False, readonly=False)
    def card_page(self, token, **kwargs):
        share = self._share(token)
        if not share.open_date and not self._is_bot():
            share.open_date = fields.Datetime.now()
        return self._page('advanced_marketing.card_page', {
            'share': share, 'card': share.card_id, 'company': share.card_id.company_id,
            'share_text': share.card_id._render_merge_tags(share.card_id.share_text or '', share._recipient())})

    @http.route('/marketing/card/<string:token>/image.png', type='http', auth='public', sitemap=False,
                readonly=False)
    def card_image(self, token, **kwargs):
        return request.make_response(self._share(token)._get_image(), headers=[
            ('Content-Type', 'image/png'), ('Cache-Control', 'public, max-age=3600')])

    @http.route('/marketing/card/<string:token>/go', type='http', auth='public', sitemap=False, readonly=False)
    def card_go(self, token, **kwargs):
        """What gets shared: social networks read the picture from it, people
        who click it go on to the card's link."""
        share = self._share(token)
        card = share.card_id
        if self._is_preview_bot():
            if not share.share_date:
                now = fields.Datetime.now()
                share.write({'share_date': now, 'open_date': share.open_date or now})
            title, text = escape(card.name), escape(
                card._render_merge_tags(card.share_text or '', share._recipient()))
            image, url = escape(share.image_url), escape(share.share_url)
            return request.make_response(
                f'<!DOCTYPE html><html><head><meta charset="utf-8"/><title>{title}</title>'
                f'<meta property="og:title" content="{title}"/><meta property="og:description" content="{text}"/>'
                f'<meta property="og:image" content="{image}"/><meta property="og:image:width" content="1200"/>'
                f'<meta property="og:image:height" content="630"/><meta property="og:url" content="{url}"/>'
                f'<meta name="twitter:card" content="summary_large_image"/>'
                f'<meta name="twitter:image" content="{image}"/></head><body></body></html>',
                headers=[('Content-Type', 'text/html; charset=utf-8')])
        if not self._is_bot():
            share.click_count += 1
            card.link_id._register_click(country_code=request.geoip.country_code)
        return request.redirect(card.link_id._redirect_url(), code=302, local=False)
