from odoo.tests import tagged

from odoo.addons.event_management.tests.common import EventCase


@tagged('post_install', '-at_install')
class TestHelpdesk(EventCase):

    def test_create_team(self):
        domain = self.env['mail.alias.domain'].create({'name': 'events.example.com'})
        self.env.company.alias_domain_id = domain
        user = self._user('u', 'event_edit_all')
        self.event.with_user(user).action_em_create_helpdesk_team()
        team = self.event.helpdesk_team_id
        self.assertEqual(self.event.help_email, 'spring-market@events.example.com')
        self.assertTrue(self.event.help_url.endswith(f'/helpdesk/{team.id}'))
        self.assertIn(self.event.help_email, self.env['mail.mail'].sudo().search(
            [('model', '=', 'em.registration'), ('res_id', '=', self._register().id)]).body_html)
        self.env['helpdesk.ticket'].create({'name': 'Parking?', 'team_id': team.id})
        self.event.invalidate_recordset()
        self.assertEqual(self.event.em_ticket_count, 1)
        other = self._make_event()
        other.action_em_create_helpdesk_team()
        self.assertEqual(other.help_email, 'spring-market-2@events.example.com')

    def test_without_an_email_domain(self):
        self.env.company.alias_domain_id = False
        action = self.event.action_em_create_helpdesk_team()
        self.assertEqual(action['tag'], 'display_notification')
        self.assertFalse(self.event.help_email)
        self.assertTrue(self.event.help_url)
