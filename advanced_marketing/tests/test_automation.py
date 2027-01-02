from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import MarketingCommon


@tagged('post_install', '-at_install')
class TestAutomation(MarketingCommon):

    def setUp(self):
        super().setUp()
        wizard = self.env['advanced.marketing.new.automation'].create({
            'flow': 'follow_up', 'name': 'Flow', 'list_ids': [(6, 0, self.mailing_list.ids)]})
        self.automation = self.env['advanced.marketing.automation'].browse(wizard.action_create()['params']['automation_id'])
        self.steps = {s.step_type: s for s in self.automation.step_ids}
        self.automation.step_ids.mailing_id.filtered(lambda m: m.channel == 'email').sudo().email_from = 'us@example.com'

    def _run(self, days=0):
        with patch.object(fields.Datetime, 'now', lambda *a: fields.Datetime.to_datetime('2030-01-01') + timedelta(days=days)), \
                self.collect_mails() as sent:
            self.env['advanced.marketing.automation'].sudo()._cron_run()
        return sent

    def _runs(self, step):
        return self.steps[step].run_ids.filtered(lambda r: r.state == 'done')

    def test_flow(self):
        self.automation.action_launch()
        self.assertEqual(len(self._run()), 3)
        self.assertEqual(self.automation.participant_count, 3)
        traces = self.steps['send_email'].mailing_id.trace_ids
        alex = traces.filtered(lambda t: t.email == 'alex@example.com')
        alex._mark('clicked')
        self.assertFalse(self._run(1))
        self.assertEqual(self._runs('create_activity').participant_id.name, 'Alex Example')
        self.assertEqual(self.contacts[0].activity_ids.summary, 'Call: clicked a link in our email')
        self._run(3)
        # who opened it gets no reminder
        self.assertEqual(sorted(self._runs('send_sms').participant_id.mapped('name')), ['Billie Example', 'Casey Example'])
        self._run(4)
        self.automation.invalidate_recordset()
        self.assertEqual(self.automation.completed_count, 3)
        self.assertEqual(len(self.steps['send_email'].mailing_id.trace_ids), 3)

    def test_leaves_when_unsubscribed(self):
        self.automation.action_launch()
        self._run()
        self.contacts[1].subscription_ids.opt_out = True
        self._run(3)
        self.assertNotIn('Billie Example', self._runs('send_sms').participant_id.mapped('name'))

    def test_condition(self):
        automation = self.automation.copy({'list_ids': [(6, 0, self.mailing_list.ids)]})
        automation.step_ids.filtered(lambda s: s.step_type != 'start').unlink()
        Step, Line = self.env['advanced.marketing.step'], self.env['advanced.marketing.step.connection']
        vip, other = self.env['advanced.marketing.tag'].create([{'name': 'VIP'}, {'name': 'Rest'}])
        condition, yes, no = Step.create([
            {'automation_id': automation.id, 'name': 'Is Alex', 'step_type': 'condition', 'condition_domain': "[('name', 'ilike', 'alex')]"},
            {'automation_id': automation.id, 'name': 'Yes', 'step_type': 'add_tag', 'tag_ids': [(6, 0, vip.ids)]},
            {'automation_id': automation.id, 'name': 'No', 'step_type': 'add_tag', 'tag_ids': [(6, 0, other.ids)]}])
        Line.create([{'from_step_id': automation._start_step().id, 'to_step_id': condition.id},
                     {'from_step_id': condition.id, 'to_step_id': yes.id}])
        Line.create({'from_step_id': condition.id, 'to_step_id': no.id})
        self.assertEqual(condition.out_connection_ids.mapped('trigger_type'), ['yes', 'no'])
        automation.action_launch()
        self._run()
        self.assertEqual([c.tag_ids.name for c in self.contacts], ['VIP', 'Rest', 'Rest'])
        with self.assertRaises(ValidationError):
            Line.create({'from_step_id': yes.id, 'to_step_id': no.id, 'trigger_type': 'opened'})

    def test_incomplete_flow_is_refused(self):
        self.steps['send_sms'].mailing_id.sudo().sms_body = False
        self.assertFalse(self.steps['send_sms'].is_ready)
        with self.assertRaisesRegex(UserError, 'Write the text message'):
            self.automation.action_launch()

    def test_test_run(self):
        wizard = self.env['advanced.marketing.automation.test'].create({
            'automation_id': self.automation.id, 'record_ref': f'advanced.marketing.contact,{self.contacts[0].id}'})
        with self.collect_mails() as sent:
            wizard.action_run()
        self.assertEqual(len(sent), 1)
        self.assertFalse(self.automation.participant_count)

    def test_copy(self):
        copy = self.automation.copy()
        self.assertEqual(copy.state, 'draft')
        self.assertEqual(len(copy.step_ids), 4)
        self.assertEqual(len(copy.connection_ids), 3)
        new, old = (a.step_ids.filtered(lambda s: s.step_type == 'send_email').mailing_id for a in (copy, self.automation))
        self.assertTrue(new and new != old)
        self.assertEqual(new.design, old.design)

    def test_all_ready_made_flows(self):
        for flow in ('blank', 'welcome', 'follow_up', 'win_back'):
            action = self.env['advanced.marketing.new.automation'].create({
                'flow': flow, 'name': flow, 'list_ids': [(6, 0, self.mailing_list.ids)]}).action_create()
            automation = self.env['advanced.marketing.automation'].browse(action['params']['automation_id'])
            automation.step_ids.mailing_id.filtered(lambda m: m.channel == 'email').sudo().email_from = 'us@example.com'
            if flow != 'blank':
                automation._check_flow()

    def test_run_workflow_step(self):
        workflow = self.env['wf.automation'].create({
            'name': 'W', 'model_id': self.env['ir.model']._get('advanced.marketing.contact').id,
            **({'trigger_type': 'manual'} if 'trigger_type' in self.env['wf.automation']._fields else {})})
        step = self.env['advanced.marketing.step'].create({
            'automation_id': self.automation.id, 'name': 'W', 'step_type': 'run_workflow', 'workflow_id': workflow.id})
        with patch.object(type(workflow), '_execute_workflow_on_record') as execute:
            step._run_action(self.env['advanced.marketing.participant'], self.contacts[0])
        execute.assert_called_once()

    def test_delete(self):
        self.automation.action_launch()
        self._run()
        self.automation.action_stop()
        mailings = self.steps['send_email'].mailing_id
        self.automation.unlink()
        self.assertFalse(mailings.exists())
