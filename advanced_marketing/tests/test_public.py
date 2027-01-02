from odoo.tests import HttpCase, tagged

from .common import MarketingCommon

BROWSER = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) Firefox/140.0'}


@tagged('post_install', '-at_install')
class TestPublic(MarketingCommon, HttpCase):

    def setUp(self):
        super().setUp()
        self.mailing = self._mailing()
        self.mailing.action_send()
        with self.collect_mails():
            self._run_mailings()
        self.trace = self.mailing.trace_ids.filtered(lambda t: t.email == 'alex@example.com')
        self.opener.headers.update(BROWSER)

    def _get(self, url, **kwargs):
        return self.url_open(url, allow_redirects=False, **kwargs)

    def test_click_and_open(self):
        link = self.mailing.link_ids
        response = self._get(f'/l/{link.code}/{self.trace.token}', headers={'User-Agent': 'Googlebot/2.1'})
        self.assertFalse(link.click_count)
        response = self._get(f'/l/{link.code}/{self.trace.token}')
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers['Location'].startswith('https://example.com/shop?a=1&b=2'))
        self.assertIn('utm_source=', response.headers['Location'])
        self.assertEqual((link.click_count, self.trace.state), (1, 'clicked'))
        other = self.mailing.trace_ids.filtered(lambda t: t.email == 'billie@example.com')
        self.assertEqual(self._get(f'/marketing/t/{other.token}/open.gif').headers['Content-Type'], 'image/gif')
        self.assertEqual(other.state, 'opened')
        self.assertEqual(self._get('/l/nothere').status_code, 404)
        self.assertIn('Hi Alex', self._get(f'/marketing/view/{self.trace.token}').text)

    def test_unsubscribe(self):
        subscription = self.contacts[0].subscription_ids
        url = f'/marketing/unsubscribe/{self.trace.token}'
        self.assertEqual(self._get(url).status_code, 303)
        self.assertFalse(subscription.opt_out, "opening the link must not unsubscribe")
        self.assertEqual(self._get(url, data={'List-Unsubscribe': 'One-Click'}).status_code, 200)
        self.assertTrue(subscription.opt_out)
        self.assertTrue(self.trace.unsubscribe_date)

    def _post(self, url, **data):
        page = self.url_open(url).text
        token = page.split('name="csrf_token" value="')[1].split('"')[0]
        return self.url_open(url, data={'csrf_token': token, **data})

    def test_preferences(self):
        club = self.env['advanced.marketing.list'].create({'name': 'Club', 'is_public': True})
        hidden = self.env['advanced.marketing.list'].create({'name': 'Secret list'})
        url = f'/marketing/preferences/{self.trace.token}'
        page = self.url_open(url).text
        self.assertTrue(page.lstrip().startswith('<!DOCTYPE html>'), page[:80])
        self.assertIn('Club', page)
        self.assertNotIn('Secret list', page)
        reason = self.env['advanced.marketing.optout.reason'].search([], limit=1)
        page = self._post(url, action='save', list_ids=[club.id, hidden.id], reason_id=reason.id, feedback='Bye').text
        self.assertIn('Your preferences are saved', page)
        contact = self.contacts[0]
        self.assertEqual(contact.list_ids, club)
        gone = contact.subscription_ids.filtered(lambda s: s.list_id == self.mailing_list)
        self.assertEqual((gone.opt_out, gone.reason_id, gone.feedback), (True, reason, 'Bye'))
        self._post(url, action='block')
        self.assertTrue(contact.is_blacklisted)
        self._post(url, action='unblock')
        contact.invalidate_recordset()
        self.assertFalse(contact.is_blacklisted)

    def test_card(self):
        card = self.env['advanced.marketing.card'].create({
            'name': 'Speakers', 'header': '{{name}}', 'target_url': 'https://example.com/event',
            'model_id': self.env['ir.model']._get('advanced.marketing.contact').id})
        design = {'blocks': [{'type': 'card', 'label': 'Share'}]}
        mailing = self._mailing(design=design, card_id=card.id)
        mailing.action_send()
        with self.collect_mails() as sent:
            self._run_mailings()
        self.assertEqual(len(sent), 3)
        share = card.share_ids.filtered(lambda s: s.res_id == self.contacts[0].id)
        self.assertIn(f'/marketing/card/{share.token}', sent[0].get_body(('html',)).get_content()
                      + sent[1].get_body(('html',)).get_content() + sent[2].get_body(('html',)).get_content())
        self.assertIn('LinkedIn', self.url_open(f'/marketing/card/{share.token}').text)
        self.assertEqual(self._get(f'/marketing/card/{share.token}/image.png').content[:4], b'\x89PNG')
        page = self._get(f'/marketing/card/{share.token}/go', headers={'User-Agent': 'LinkedInBot/1.0'})
        self.assertIn('og:image', page.text)
        response = self._get(f'/marketing/card/{share.token}/go')
        self.assertTrue(response.headers['Location'].startswith('https://example.com/event'))
        share.invalidate_recordset()
        self.assertEqual((card.opened_count, card.shared_count, card.click_count), (1, 1, 1))

    def test_ui(self):
        """The dashboard, designer and visual editor open and work."""
        self.env.ref('base.user_admin').write({'password': 'admin'})
        draft = self._mailing()
        self.authenticate('admin', 'admin')
        self.browser_js(
            f'/odoo/action-advanced_marketing.action_am_email/{draft.id}',
            """
            const wait = async (test) => { for (let i = 0; i < 100; i++) { const r = test(); if (r) return r;
                await new Promise((d) => setTimeout(d, 100)); } throw new Error("timeout: " + test); };
            (async () => {
                await wait(() => document.querySelector('.o_am_designer .o_am_block'));
                [...document.querySelectorAll('.o_am_palette button')].find((b) => b.textContent.includes('Heading')).click();
                await wait(() => document.querySelectorAll('.o_am_block').length === 3);
                const clean = () => document.querySelector('.o_form_status_indicator_buttons.invisible');
                // each change is undone on its own, however fast they follow
                [...document.querySelectorAll('.o_am_palette button, .o_am_tabs button')].find((b) => b.textContent.includes('Blocks')).click();
                await wait(() => document.querySelector('.o_am_palette'));
                [...document.querySelectorAll('.o_am_palette button')].find((b) => b.textContent.includes('Divider')).click();
                await wait(() => document.querySelectorAll('.o_am_block').length === 4);
                document.querySelector('button[title=Undo]').click();
                await wait(() => document.querySelectorAll('.o_am_block').length === 3);
                await wait(() => !clean());
                document.querySelector('.o_form_button_save').click();
                await wait(clean);
                console.log('test successful');
            })().catch((e) => console.error(e.message));
            """, ready="true", login='admin')
        draft.invalidate_recordset()
        self.assertEqual([block['type'] for block in draft.design['blocks']], ['text', 'button', 'heading'])
