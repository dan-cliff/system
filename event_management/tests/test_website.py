import re

from odoo import http
from odoo.exceptions import UserError
from odoo.tests import HttpCase, tagged

from .common import EventCase


@tagged('post_install', '-at_install')
class TestWebsite(EventCase, HttpCase):

    def _post(self, url, **data):
        self.authenticate(None, None) if not getattr(self, 'session', None) else None
        return self.url_open(url, data={'csrf_token': http.Request.csrf_token(self), **data})

    def _last(self):
        return self.env['em.registration'].search([('event_id', '=', self.event.id)], order='id desc', limit=1)

    def test_pages(self):
        self.assertIn('Spring Market', self.url_open('/events').text)
        page = self.url_open(self.event.website_url).text
        for text in ('Adult', 'Cabin', 'Ask for a stall'):
            self.assertIn(text, page)
        self.assertIn('BEGIN:VEVENT', self.url_open(f'{self.event.website_url}/calendar.ics').text)
        self.assertEqual(self.url_open('/events?when=past').status_code, 200)
        self.assertIn(self.event.website_url, self.url_open('/sitemap.xml').text)

    def test_unpublished_or_draft_is_not_found(self):
        url = self.event.website_url
        self.event.is_published = False
        self.assertEqual(self.url_open(url).status_code, 404)
        self.event.write({'is_published': True, 'state': 'draft'})
        self.assertEqual(self.url_open(url).status_code, 404)

    def test_staff_preview_and_publish(self):
        planner = self._user('planner', 'event_edit_all')
        self._user('outsider')
        url = self.event.website_url
        event = self.event.with_user(planner)
        event.action_unpublish()
        self.assertEqual(event.open_website_url()['params']['path'], url)
        self.authenticate('planner', 'planner')
        page = self.url_open(url)
        self.assertEqual(page.status_code, 200)
        self.assertIn('not published yet', page.text)
        self.assertEqual(self.url_open(f'{url}/register?main_{self.free.id}=1').status_code, 404)
        self.authenticate('outsider', 'outsider')
        self.assertEqual(self.url_open(url).status_code, 404)
        event.action_publish()
        self.authenticate(None, None)
        page = self.url_open(url)
        self.assertEqual(page.status_code, 200)
        self.assertNotIn('Preview.', page.text)

    def test_button_opens_a_website_of_the_events_company(self):
        company = self.env['res.company'].create({'name': 'Other Company'})
        self.env.user.company_ids += company
        event = self._make_event(company_id=company.id, is_published=False)
        with self.assertRaisesRegex(UserError, 'no website'):
            event.open_website_url()
        with self.assertRaisesRegex(UserError, 'no website'):
            event.action_publish()
        website = self.env['website'].create({'name': 'Other', 'company_id': company.id})
        self.assertEqual(event.open_website_url()['params']['website_id'], website.id)
        website.domain = 'https://other.example.com'
        self.assertTrue(event.open_website_url()['url'].startswith('https://other.example.com/odoo/'))

    def test_sections_follow_the_type(self):
        self.type_all.write({'show_vendors': False, 'show_accommodation': False})
        page = self.url_open(self.event.website_url).text
        self.assertNotIn('Ask for a stall', page)
        self.assertNotIn('Cabin', page)
        self.type_all.show_attendees = False
        self.assertNotIn('Adult', self.url_open(self.event.website_url).text)

    def test_register_free(self):
        url = f'{self.event.website_url}/register'
        form = self.url_open(f'{url}?main_{self.free.id}=2')
        self.assertIn('Who is coming', form.text)
        response = self._post(url, **{
            f'main_{self.free.id}': '2', 'contact_name': 'Sam', 'email': 'sam@example.com',
            f'name_{self.free.id}_1': 'Kim'})
        registration = self._last()
        self.assertEqual(registration.state, 'confirmed')
        self.assertEqual(set(registration.attendee_ids.mapped('name')), {'Sam', 'Kim'})
        self.assertIn('You are registered', response.text)
        self.assertIn(registration.attendee_ids[0].barcode, response.text)

    def test_register_paid_goes_to_the_cart(self):
        response = self._post(f'{self.event.website_url}/register', **{
            f'main_{self.paid.id}': '2', f'stay_{self.cabin.id}': '1', 'contact_name': 'Sam',
            'email': 'sam@example.com'})
        self.assertTrue(re.search(r'/shop/cart', response.url), response.url)
        self.assertIn('Spring Market – Adult', response.text)
        registration = self._last()
        self.assertEqual(registration.state, 'pending')
        self.assertEqual(registration.sale_order_ids.amount_total, 140)

    def test_mistakes_are_shown(self):
        response = self._post(f'{self.event.website_url}/register', **{
            f'main_{self.free.id}': '1', 'contact_name': 'Sam', 'email': 'nonsense'})
        self.assertIn('This email address is not valid.', response.text)
        self.assertFalse(self._last())
        self._post(f'{self.event.website_url}/register', **{
            f'main_{self.free.id}': '1', 'contact_name': 'Bot', 'email': 'bot@example.com', 'website_url': 'x'})
        self.assertFalse(self._last())

    def test_vendor(self):
        url = f'{self.event.website_url}/vendor'
        self.assertIn('Your business', self.url_open(url).text)
        response = self._post(url, **{
            f'main_{self.stall.id}': '1', 'business_name': 'Kim Crafts', 'contact_name': 'Kim',
            'email': 'kim@example.com', 'phone': '1', 'products_sold': 'Pots', 'needs_power': '1'})
        self.assertIn('we have your request', response.text)
        registration = self._last()
        self.assertEqual((registration.state, registration.needs_power), ('submitted', True))

    def test_portal(self):
        from odoo.tests import new_test_user
        user = new_test_user(self.env, 'portal_em', groups='base.group_portal', email='portal@example.com')
        mine = self._register(partner_id=user.partner_id.id)
        other = self._register(email='other@example.com')
        self.assertNotIn(other.attendee_ids.barcode, self.url_open(f'/my/registrations/{other.id}').text)
        self.authenticate('portal_em', 'portal_em')
        self.assertIn(mine.name, self.url_open('/my/registrations').text)
        self.assertNotIn(other.name, self.url_open('/my/registrations').text)
        self.assertIn(mine.attendee_ids.barcode, self.url_open(f'/my/registrations/{mine.id}').text)
        self.assertNotIn(other.attendee_ids.barcode, self.url_open(f'/my/registrations/{other.id}').text)
        self.assertEqual(self.url_open('/my').status_code, 200)
