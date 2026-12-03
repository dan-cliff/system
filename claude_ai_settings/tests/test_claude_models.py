from unittest.mock import patch

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.claude_ai_settings.models import res_config_settings


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self.payload, self.status_code, self.text = payload, status_code, ''

    def json(self):
        return self.payload


@tagged('post_install', '-at_install')
class TestClaudeModels(TransactionCase):

    def setUp(self):
        super().setUp()
        params = self.env['ir.config_parameter'].sudo()
        for param in ('claude_ai_settings.api_key', 'ai.anthropic_key'):
            params.set_param(param, False)
        self.Settings = self.env['res.config.settings']

    def test_lists_models_live_with_paging(self):
        pages = [
            FakeResponse({'data': [{'id': 'claude-opus-5-5', 'display_name': 'Claude Opus 5.5'}],
                          'has_more': True, 'last_id': 'claude-opus-5-5'}),
            FakeResponse({'data': [{'id': 'claude-haiku-5-5', 'display_name': 'Claude Haiku 5.5'}],
                          'has_more': False, 'last_id': 'claude-haiku-5-5'}),
        ]
        with patch.object(res_config_settings.requests, 'get', side_effect=pages) as get:
            result = self.Settings.claude_ai_list_models('typed-key')
        self.assertFalse(result['error'])
        self.assertEqual([m['id'] for m in result['models']], ['claude-opus-5-5', 'claude-haiku-5-5'])
        self.assertEqual(get.call_args_list[0].kwargs['headers']['x-api-key'], 'typed-key')
        self.assertEqual(get.call_args_list[1].kwargs['params']['after_id'], 'claude-opus-5-5')

    def test_saved_key_bad_key_and_no_key(self):
        self.assertTrue(self.Settings.claude_ai_list_models()['error'])
        self.env['ir.config_parameter'].sudo().set_param('ai.anthropic_key', 'odoo-ai-key')
        with patch.object(res_config_settings.requests, 'get', return_value=FakeResponse({}, 401)) as get:
            result = self.Settings.claude_ai_list_models()
        self.assertEqual(get.call_args.kwargs['headers']['x-api-key'], 'odoo-ai-key')
        self.assertTrue(result['error'])
        self.assertEqual(result['models'], [])

    def test_saved_as_system_parameter(self):
        self.Settings.create({'claude_model': 'claude-haiku-5-5'}).execute()
        self.assertEqual(self.env['ir.config_parameter'].sudo().get_param('claude_ai_settings.model'),
                         'claude-haiku-5-5')

    def test_admins_only(self):
        user = new_test_user(self.env, login='claude_models_user', groups='base.group_user')
        with self.assertRaises(AccessError):
            self.Settings.with_user(user).claude_ai_list_models()
