from odoo.tests import tagged

from odoo.addons.event_management.tests.common import EventCase


@tagged('post_install', '-at_install')
class TestRisk(EventCase):

    def test_assessment_from_event(self):
        assessment = self.env['risk.assessment'].with_context(
            self.event.action_em_new_risk_assessment()['context']).create({})
        self.assertEqual(assessment.em_event_id, self.event)
        self.assertEqual((assessment.name, assessment.activity_start), (self.event.name, self.event.date_start))
        self.assertEqual(self.event.em_risk_count, 1)
