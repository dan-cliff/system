import logging

import requests

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

_logger = logging.getLogger(__name__)

CLAUDE_MODELS_URL = 'https://api.anthropic.com/v1/models'
CLAUDE_API_VERSION = '2023-06-01'


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    claude_api_key = fields.Char(
        string='Claude AI API Key',
        config_parameter='claude_ai_settings.api_key',
        help='Used by other apps in this database to authenticate with the Claude AI API '
             'for AI agent features.',
    )
    claude_model = fields.Char(
        string='Claude Model',
        config_parameter='claude_ai_settings.model',
        help='The Claude model every Claude AI request in this database uses. '
             'The list comes live from Claude. Leave empty to let each app use its own default.',
    )
    gemini_api_key = fields.Char(
        string='Google Gemini API Key',
        config_parameter='claude_ai_settings.gemini_api_key',
        help='Used by other apps in this database to authenticate with the Google Gemini API '
             'for AI agent features.',
    )

    @api.model
    def claude_ai_list_models(self, api_key=None):
        """The models Claude offers this key, newest first, fetched live from
        Claude's Models API (called by the Claude Model setting each time it
        loads). Uses the key typed on the settings page, else the saved Claude
        key, else the Odoo AI app's Anthropic key.

        Returns ``{'models': [{'id', 'name'}], 'error': message or False}``.
        """
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_('Only administrators can list the Claude models.'))
        params = self.env['ir.config_parameter'].sudo()
        key = (api_key or params.get_param('claude_ai_settings.api_key')
               or params.get_param('ai.anthropic_key') or '').strip()
        if not key:
            return {'models': [], 'error': _('Add a Claude AI API key above to choose a model.')}
        models_found, after = [], None
        try:
            for _page in range(10):
                query = {'limit': 1000}
                if after:
                    query['after_id'] = after
                response = requests.get(
                    CLAUDE_MODELS_URL, params=query, timeout=20,
                    headers={'x-api-key': key, 'anthropic-version': CLAUDE_API_VERSION})
                if response.status_code in (401, 403):
                    return {'models': [], 'error': _('Claude did not accept the API key, so the models '
                                                     'could not be listed.')}
                if response.status_code >= 400:
                    _logger.warning('Claude models list failed (%s): %s', response.status_code, response.text[:500])
                    return {'models': [], 'error': _('Claude could not list its models right now '
                                                     '(error %s). Please try again.', response.status_code)}
                payload = response.json()
                models_found += [{'id': m['id'], 'name': m.get('display_name') or m['id']}
                                 for m in payload.get('data', []) if m.get('id')]
                if not payload.get('has_more') or not payload.get('last_id'):
                    break
                after = payload['last_id']
        except requests.RequestException as exc:
            _logger.warning('Claude models list failed: %s', exc)
            return {'models': [], 'error': _('Claude could not be reached to list its models. '
                                             'Please check the connection and try again.')}
        except ValueError:
            return {'models': [], 'error': _('Claude sent an answer that could not be read. Please try again.')}
        return {'models': models_found, 'error': False}

    def action_open_anthropic_console(self):
        return {
            'type': 'ir.actions.act_url',
            'url': 'https://console.anthropic.com/settings/keys',
            'target': 'new',
        }

    def action_open_google_ai_studio(self):
        return {
            'type': 'ir.actions.act_url',
            'url': 'https://aistudio.google.com/apikey',
            'target': 'new',
        }
