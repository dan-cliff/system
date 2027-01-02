# -*- coding: utf-8 -*-
import base64
import json
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.hazard_ai_analysis.models import hazard_ai

PNG = b'iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAFElEQVR4nGM8oaHBgA0wYRUdtBIA4DgBKJ8lCQoAAAAASUVORK5CYII='

ANSWER = {
    'summary': 'A tidy workshop with one electrical hazard.',
    'hazards': [{
        'title': 'Frayed power lead across walkway',
        'description': 'The lead to the bench grinder is frayed near the plug and runs across the walkway.',
        'category': 'electrical',  # matched without regard to case
        'where_in_photos': 'Bottom left, by the grinder',
        'photo_numbers': [2, 9],  # 9 doesn't exist: ignored
        'likelihood': 'Likely',
        'consequence': 'Major',
        'immediate_action': 'Unplug the grinder and tag the lead out of service.',
        'actions': [
            {'title': 'Replace the damaged lead', 'description': 'Fit a new tested lead.',
             'control_type': 'Eliminate', 'priority': 'critical', 'due_in_days': 1},
            {'title': 'Route leads off the walkway', 'description': 'Use a cable cover.',
             'control_type': 'Engineering', 'priority': 'important', 'due_in_days': 14},
        ],
    }, {
        'title': 'Unknown option values',
        'description': 'Options the AI made up are left empty.',
        'category': 'Nonsense', 'where_in_photos': '', 'photo_numbers': [],
        'likelihood': 'Maybe', 'consequence': 'Bad', 'immediate_action': '', 'actions': [],
    }],
}


class FakeResponse:
    status_code = 200

    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload


@tagged('post_install', '-at_install')
class TestHazardAi(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        params = cls.env['ir.config_parameter'].sudo()
        for _provider, param in hazard_ai.KEY_PARAMS:
            params.set_param(param, False)
        params.set_param(hazard_ai.MODEL_PARAM, False)
        cls.user = new_test_user(
            cls.env, login='hazard_ai_user',
            groups='base.group_user,hazard_ai_analysis.group_hazard_analysis_edit_own,'
                   'hazard_management.group_hazard_edit_own')
        cls.analyst_only = new_test_user(
            cls.env, login='hazard_ai_only', groups='base.group_user,hazard_ai_analysis.group_hazard_analysis_edit_own')
        cls.analysis = cls.env['hazard.photo.analysis'].with_user(cls.user).create({
            'name': 'Workshop walk-through', 'location_description': 'Workshop',
            'photo_ids': [(0, 0, {'name': 'Bench', 'image_1920': PNG, 'sequence': 1}),
                          (0, 0, {'name': 'Grinder', 'image_1920': PNG, 'sequence': 2})],
        })

    def _set_key(self, param='claude_ai_settings.api_key'):
        self.env['ir.config_parameter'].sudo().set_param(param, 'test-key')

    def test_no_ai(self):
        self.assertFalse(self.analysis.ai_available)
        with self.assertRaises(UserError):
            self.analysis.action_ai_analyse()

    def test_claude_request_and_findings(self):
        self._set_key()
        self.assertTrue(self.analysis.ai_available)
        payload = {'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': json.dumps(ANSWER)}]}
        with patch.object(hazard_ai.requests, 'post', return_value=FakeResponse(payload)) as post:
            self.analysis.with_user(self.user).action_ai_analyse()
        body = post.call_args.kwargs['json']
        self.assertEqual(body['model'], hazard_ai.CLAUDE_MODEL)
        images = [block for block in body['messages'][0]['content'] if block['type'] == 'image']
        self.assertEqual(len(images), 2)
        self.assertEqual(images[0]['source']['media_type'], 'image/jpeg')
        self.assertIn('json_schema', json.dumps(body['output_config']))

        analysis = self.analysis
        self.assertEqual(analysis.state, 'analysed')
        self.assertEqual(analysis.ai_provider, 'Claude')
        self.assertEqual(analysis.summary, ANSWER['summary'])
        self.assertEqual(len(analysis.finding_ids), 2)
        lead, unknown = analysis.finding_ids.sorted('sequence')
        self.assertEqual(lead.category_id, self.env.ref('hazard_management.category_electrical'))
        self.assertEqual(lead.risk_level_id, self.env.ref('hazard_management.risk_level_high'))
        self.assertEqual(lead.photo_ids.name, 'Grinder')
        self.assertEqual(len(lead.recommendation_ids), 2)
        first = lead.recommendation_ids.sorted('sequence')[0]
        self.assertEqual(first.priority, '3')
        self.assertEqual(first.control_type_id, self.env.ref('hazard_management.control_type_eliminate'))
        self.assertFalse(unknown.category_id or unknown.likelihood_id or unknown.consequence_id)

        # Untick one, then raise the hazard reports.
        unknown.include = False
        analysis.with_user(self.user).action_create_hazards()
        self.assertEqual(analysis.state, 'done')
        hazard = analysis.hazard_ids
        self.assertEqual(len(hazard), 1)
        self.assertEqual(lead.hazard_id, hazard)
        self.assertEqual(hazard.name, 'Frayed power lead across walkway')
        self.assertEqual(hazard.location_description, 'Workshop – Bottom left, by the grinder')
        self.assertEqual(hazard.photo_ids.name, 'Grinder')
        self.assertEqual(hazard.priority, '3')
        self.assertEqual(hazard.action_count, 2)
        self.assertEqual(hazard.state, 'controlling')
        self.assertEqual(hazard.create_uid, self.user)

    def test_chosen_claude_model(self):
        """The Claude model chosen in General Settings is used for the request."""
        self._set_key()
        self.env['ir.config_parameter'].sudo().set_param('claude_ai_settings.model', 'claude-haiku-5-5')
        payload = {'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': json.dumps(
            {'summary': 'Nothing found.', 'hazards': []})}]}
        with patch.object(hazard_ai.requests, 'post', return_value=FakeResponse(payload)) as post:
            self.analysis.with_user(self.user).action_ai_analyse()
        self.assertEqual(post.call_args.kwargs['json']['model'], 'claude-haiku-5-5')

    def test_gemini_fallback(self):
        self._set_key('claude_ai_settings.gemini_api_key')
        payload = {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [
            {'text': '```json\n' + json.dumps({'summary': 'Nothing found.', 'hazards': []}) + '\n```'}]}}]}
        with patch.object(hazard_ai.requests, 'post', return_value=FakeResponse(payload)) as post:
            self.analysis.with_user(self.user).action_ai_analyse()
        self.assertIn('gemini', post.call_args.args[0])
        self.assertEqual(self.analysis.ai_provider, 'Gemini')
        self.assertFalse(self.analysis.finding_ids)

    def test_raising_hazards_needs_hazards_permission(self):
        analysis = self.env['hazard.photo.analysis'].with_user(self.analyst_only).create({
            'name': 'Yard', 'photo_ids': [(0, 0, {'image_1920': PNG})]})
        self._set_key()
        payload = {'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': json.dumps(ANSWER)}]}
        with patch.object(hazard_ai.requests, 'post', return_value=FakeResponse(payload)):
            analysis.with_user(self.analyst_only).action_ai_analyse()
        with self.assertRaises(AccessError):
            analysis.with_user(self.analyst_only).action_create_hazards()

    def test_analyses_are_private(self):
        with self.assertRaises(AccessError):
            self.analysis.with_user(self.analyst_only).read(['name'])
