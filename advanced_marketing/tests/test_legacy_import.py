from odoo.tests import HttpCase, tagged

from .common import MarketingCommon


@tagged('post_install', '-at_install')
class TestLegacyImport(MarketingCommon, HttpCase):

    def _import(self):
        self.env['advanced.marketing.legacy.import'].create({}).action_import()
        self.env['advanced.marketing.legacy.import']._cron_import()

    def test_import(self):
        if 'mailing.mailing' not in self.env:
            self.skipTest("Odoo's marketing apps are not installed")
        old_list = self.env['mailing.list'].create({'name': 'Old list', 'is_public': True})
        alex, billie = self.env['mailing.contact'].create([
            {'name': 'Old Alex', 'email': 'old.alex@example.com', 'subscription_ids': [(0, 0, {'list_id': old_list.id})]},
            {'name': 'Old Billie', 'email': 'old.billie@example.com',
             'subscription_ids': [(0, 0, {'list_id': old_list.id, 'opt_out': True})]}])
        old = self.env['mailing.mailing'].create({
            'subject': 'Old news', 'contact_list_ids': [(6, 0, old_list.ids)],
            'mailing_model_id': self.env['ir.model']._get('mailing.list').id,
            'body_html': '<p>Hello</p><a href="/unsubscribe_from_list">Stop</a>'})
        old.state = 'done'
        queued = self.env['mailing.mailing'].create({
            'subject': 'Queued', 'contact_list_ids': [(6, 0, old_list.ids)],
            'mailing_model_id': self.env['ir.model']._get('mailing.list').id})
        queued.state = 'in_queue'
        trace = self.env['mailing.trace'].create({
            'mass_mailing_id': old.id, 'model': 'mailing.contact', 'res_id': alex.id, 'email': alex.email,
            'trace_status': 'open', 'sent_datetime': '2026-01-01', 'open_datetime': '2026-01-02'})
        tracker = self.env['link.tracker'].create({'url': 'https://example.com/old', 'title': 'Old page'})
        code = tracker.link_code_ids.code
        self.env['link.tracker.click'].create({'link_id': tracker.id, 'ip': '1.2.3.4'})
        token = old._generate_mailing_recipient_token(alex.id, alex.email)

        self._import()
        new_list = self.env['advanced.marketing.list'].search([('legacy_id', '=', old_list.id)])
        self.assertEqual((new_list.name, new_list.is_public, new_list.contact_count, new_list.optout_count),
                         ('Old list', True, 1, 1))
        new = self.Mailing.search([('legacy_id', '=', old.id)])
        self.assertEqual((new.state, new.list_ids, new.open_rate), ('sent', new_list, 100.0))
        self.assertEqual(self.Mailing.search([('legacy_id', '=', queued.id)]).state, 'draft')
        link = self.env['advanced.marketing.link'].search([('code', '=', code)])
        self.assertEqual((link.url, link.click_count), ('https://example.com/old', 1))
        new_trace = self.env['advanced.marketing.trace'].search([('legacy_id', '=', trace.id)])
        self.assertEqual(new_trace.res_model, 'advanced.marketing.contact')

        # again: nothing twice
        counts = [self.env[m].search_count([]) for m in ('advanced.marketing.contact', 'advanced.marketing.trace')]
        self._import()
        self.assertEqual(counts, [self.env[m].search_count([]) for m in (
            'advanced.marketing.contact', 'advanced.marketing.trace')])

        # the links of the old app, which answers them only while it is installed
        from odoo.addons.advanced_marketing.models.ir_http import IrHttp
        self.assertTrue(IrHttp._marketing_check_old_token(self.env, old.id, alex.id, alex.email, token))
        self.assertFalse(IrHttp._marketing_check_old_token(self.env, old.id, billie.id, alex.email, token))
        self.assertEqual(IrHttp._marketing_old_trace(self.env, old.id, alex.id, alex.email), new_trace)

    def test_replace_old_apps(self):
        """The old apps only go once everything is copied, and never take another app along."""
        if 'mailing.mailing' not in self.env:
            self.skipTest("Odoo's marketing apps are not installed")
        from unittest.mock import patch
        Import = self.env['advanced.marketing.legacy.import']
        Module = type(self.env['ir.module.module'])
        old_list = self.env['mailing.list'].create({'name': 'Old list'})
        modules, keep = Import._old_modules()
        self.assertIn('mass_mailing', modules.mapped('name'))
        self.assertFalse(Import._all_copied())
        uninstalled = []
        with patch.object(Module, 'button_uninstall', lambda records: uninstalled.extend(records.mapped('name'))):
            with patch.object(type(Import), '_import_lists', side_effect=ValueError('broken')), \
                    self.assertLogs('odoo.addons.advanced_marketing.wizard.legacy_import', 'ERROR'):
                Import._replace_old_apps()
            self.assertFalse(uninstalled, "a failed copy must leave them installed")
            with patch('odoo.addons.advanced_marketing.wizard.legacy_import.INSTALL_TIME', -1):
                Import._replace_old_apps()
            self.assertFalse(uninstalled, "a copy that isn't finished must leave them installed")
            self.assertTrue(self.env.ref('advanced_marketing.ir_cron_am_import').active)
            Import._replace_old_apps()
            self.assertEqual(set(uninstalled), set(modules.mapped('name')))
        self.assertTrue(self.env['advanced.marketing.list'].search([('legacy_id', '=', old_list.id)]))
        # another app that needs Link Tracker
        other = self.env['ir.module.module'].create({'name': 'am_test_other', 'state': 'installed'})
        self.env['ir.module.module.dependency'].create({'name': 'link_tracker', 'module_id': other.id})
        modules, keep = Import._old_modules()
        self.assertEqual(keep.mapped('name'), ['link_tracker'])
        self.assertIn('mass_mailing', modules.mapped('name'))

    def test_half_sent_mailing(self):
        """A mailing Odoo's app was sending goes on without writing to anyone twice."""
        mailing = self._mailing()
        mailing.legacy_id = 81
        contact = self.contacts[0]
        self.env['advanced.marketing.trace'].create({
            'mailing_id': mailing.id, 'email': contact.email, 'res_model': contact._name, 'res_id': contact.id,
            'legacy_id': 82, 'state': 'sent', 'sent_date': '2026-01-01'})
        mailing.action_send()
        with self.collect_mails() as sent:
            self._run_mailings()
        self.assertEqual(sorted(m['To'] for m in sent), sorted(m['To'] for m in sent if 'alex@' not in m['To']))
        self.assertEqual(len(sent), 2)

    def test_old_links(self):
        """Without Odoo's apps, links in messages they sent still work."""
        if 'mailing.mailing' in self.env:
            self.skipTest("Odoo's marketing apps answer these links themselves")
        import hashlib
        import hmac
        mailing = self._mailing()
        mailing.write({'legacy_id': 71, 'state': 'sent'})
        contact = self.contacts[0]
        trace = self.env['advanced.marketing.trace'].create({
            'mailing_id': mailing.id, 'email': contact.email, 'res_model': contact._name, 'res_id': contact.id,
            'legacy_id': 72, 'legacy_code': 'abC', 'state': 'sent', 'sent_date': '2026-01-01'})
        self.env['advanced.marketing.link'].create({'url': 'https://example.com/old', 'code': 'Zz9', 'name': 'Old'})
        secret = self.env['ir.config_parameter'].sudo().get_param('database.secret')
        token = hmac.new(secret.encode(), repr((self.env.cr.dbname, 71, 73, contact.email)).encode(),
                         hashlib.sha512).hexdigest()

        def location(path):
            return self.url_open(path, allow_redirects=False).headers.get('Location', '')
        self.assertTrue(location('/r/Zz9/m/72').endswith(f'/l/Zz9/{trace.token}'))
        query = f'document_id=73&email={contact.email}&hash_token={token}'
        self.assertTrue(location(f'/mailing/71/unsubscribe?{query}').endswith(f'/marketing/preferences/{trace.token}'))
        self.assertTrue(location('/sms/71/abC').endswith(f'/marketing/preferences/{trace.token}'))
        self.assertEqual(self.url_open(f'/mailing/71/unsubscribe?{query}x').status_code, 404)
        self.url_open('/mailing/71/unsubscribe_oneclick', data={
            'document_id': 73, 'email': contact.email, 'hash_token': token})
        self.assertTrue(contact.subscription_ids.opt_out)
