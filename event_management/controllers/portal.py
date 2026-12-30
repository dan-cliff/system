from odoo import http
from odoo.exceptions import AccessError, MissingError
from odoo.http import request

from odoo.addons.portal.controllers.portal import CustomerPortal, pager as portal_pager


class EventCustomerPortal(CustomerPortal):

    def _em_registration_domain(self):
        partner = request.env.user.partner_id
        return [('partner_id', 'child_of', partner.commercial_partner_id.id),
                ('state', 'in', ('pending', 'submitted', 'confirmed'))]

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        if 'em_registration_count' in counters:
            values['em_registration_count'] = request.env['em.registration'].sudo().search_count(
                self._em_registration_domain())
        return values

    @http.route(['/my/registrations', '/my/registrations/page/<int:page>'], type='http', auth='user', website=True)
    def portal_my_registrations(self, page=1, **kw):
        # Portal users have no access rights on registrations: the domain above
        # is what limits them to their own.
        Registration = request.env['em.registration'].sudo()
        domain = self._em_registration_domain()
        pager = portal_pager(url='/my/registrations', total=Registration.search_count(domain), page=page,
                             step=self._items_per_page)
        values = self._prepare_portal_layout_values()
        values.update({
            'registrations': Registration.search(domain, order='event_date_start desc, id desc',
                                                 limit=self._items_per_page, offset=pager['offset']),
            'page_name': 'em_registration', 'default_url': '/my/registrations', 'pager': pager,
        })
        return request.render('event_management.portal_my_registrations', values)

    @http.route('/my/registrations/<int:registration_id>', type='http', auth='public', website=True)
    def portal_my_registration(self, registration_id, access_token=None, registered=None, **kw):
        Registration = request.env['em.registration'].sudo()
        own = not request.env.user._is_public() and Registration.search(
            [('id', '=', registration_id)] + self._em_registration_domain(), limit=1)
        if own:
            registration = own
        else:
            try:
                registration = self._document_check_access('em.registration', registration_id, access_token)
            except (AccessError, MissingError):
                return request.redirect('/my')
        return request.render('event_management.portal_my_registration', {
            'registration': registration, 'event': registration.event_id, 'page_name': 'em_registration',
            'registered': registered, 'token': access_token,
        })
