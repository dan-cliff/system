from odoo import fields, models


class EmEvent(models.Model):
    _inherit = 'em.event'

    em_risk_count = fields.Integer('Risk Assessment Count', compute='_compute_em_risk_count')

    def _compute_em_risk_count(self):
        self._em_link_count('risk.assessment', 'em_risk_count')

    def _em_risk_defaults(self):
        self.ensure_one()
        venue = self.venue_id
        return {
            'default_name': self.name,
            'default_activity_start': fields.Datetime.to_string(self.date_start),
            'default_activity_location': ', '.join(
                part for part in (venue.name, venue and venue._em_address()) if part) or False,
        }

    def action_em_new_risk_assessment(self):
        return self._em_new_action('risk.assessment', self.env._('Risk Assessment'), self._em_risk_defaults())

    def action_view_em_risk_assessments(self):
        return self._em_link_action('risk.assessment', self.env._('Risk Assessments'),
                                    'risk_management.action_risk_assessment', self._em_risk_defaults())
