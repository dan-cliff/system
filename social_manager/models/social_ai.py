"""AI helpers for Social Manager.

Social Manager has no AI credentials of its own. It uses the first key it finds,
preferring Claude/Anthropic and falling back to Google Gemini:

1. Claude AI key in Settings > General Settings > Integrations (claude_ai_settings),
2. Anthropic key of the Odoo AI app (ai / ai_anthropic),
3. Google Gemini key in Settings > General Settings > Integrations,
4. Google key of the Odoo AI app.

Neither AI app is a dependency: without a key the AI buttons are hidden, the
background jobs are skipped and an explicit call raises a friendly UserError. The
Social Manager settings decide whether content may be shared with the AI at all
(AI Analysis / AI Recommendations).
"""
import json
import logging

import requests

from odoo import api, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

CLAUDE_API_URL = 'https://api.anthropic.com/v1/messages'
CLAUDE_MODEL = 'claude-opus-5-5'
CLAUDE_API_VERSION = '2023-06-01'
# Lets the API retry a declined request on a suitable model instead of failing.
CLAUDE_FALLBACK_BETA = 'server-side-fallback-2026-07-01'
GEMINI_MODEL = 'gemini-2.5-flash'
GEMINI_API_URL = 'https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent'

MODEL_PARAM = 'claude_ai_settings.model'

# (provider, system parameter) in order of preference.
KEY_PARAMS = [
    ('claude', 'claude_ai_settings.api_key'),
    ('claude', 'ai.anthropic_key'),
    ('gemini', 'claude_ai_settings.gemini_api_key'),
    ('gemini', 'ai.google_key'),
]
PARAM_AI_ANALYSIS = 'social_manager.ai_analysis'
PARAM_AI_RECOMMENDATIONS = 'social_manager.ai_recommendations'
NO_AI_MESSAGE = (
    'No AI is set up. Add a Claude AI (preferred) or Google Gemini API key in '
    'Settings > General Settings > Integrations, or in the Odoo AI app settings.'
)


def claude_model(env):
    """The Claude model every AI request uses: the one chosen in Settings ›
    General Settings › Integrations (``claude_ai_settings.model``), else this
    app's default. Read directly so the app works without claude_ai_settings."""
    return (env['ir.config_parameter'].sudo().get_param(MODEL_PARAM) or '').strip() or CLAUDE_MODEL


def ai_credentials(env):
    """(provider, api key) of the first AI key set, or (None, '') when no AI is set up."""
    params = env['ir.config_parameter'].sudo()
    for provider, param in KEY_PARAMS:
        key = (params.get_param(param) or '').strip()
        if key:
            return provider, key
    return None, ''


def ai_provider_label(env):
    provider, _key = ai_credentials(env)
    return {'claude': 'Claude', 'gemini': 'Gemini'}.get(provider, 'the AI')


def _flag(env, param):
    return env['ir.config_parameter'].sudo().get_param(param) in ('True', 'true', '1')


def ai_analysis_enabled(env):
    """AI Analysis is ticked in the Social Manager settings and an AI key is set."""
    return _flag(env, PARAM_AI_ANALYSIS) and bool(ai_credentials(env)[1])


def ai_recommendations_enabled(env):
    """AI Recommendations is ticked in the Social Manager settings and an AI key is set."""
    return _flag(env, PARAM_AI_RECOMMENDATIONS) and bool(ai_credentials(env)[1])


def ai_check(env, param, feature):
    """Raise a clear error when an AI feature can't run."""
    if not _flag(env, param):
        raise UserError(
            '%s is turned off. Turn it on in Settings > Social Manager > Integrations.' % feature
        )
    if not ai_credentials(env)[1]:
        raise UserError(NO_AI_MESSAGE)


def ai_request_text(env, prompt, system='', max_tokens=16000, timeout=300):
    """Send one prompt to the configured AI and return its answer, raising UserError on failure."""
    provider, api_key = ai_credentials(env)
    if not api_key:
        raise UserError(NO_AI_MESSAGE)
    if provider == 'claude':
        return _claude(env, api_key, prompt, system, max_tokens, timeout)
    return _gemini(api_key, prompt, system, max_tokens, timeout)


def _claude(env, api_key, prompt, system, max_tokens, timeout):
    body = {
        'model': claude_model(env),
        'max_tokens': max_tokens,
        'messages': [{'role': 'user', 'content': prompt}],
        'fallbacks': 'default',
    }
    if system:
        body['system'] = system
    try:
        response = requests.post(
            CLAUDE_API_URL,
            headers={
                'x-api-key': api_key,
                'anthropic-version': CLAUDE_API_VERSION,
                'anthropic-beta': CLAUDE_FALLBACK_BETA,
                'content-type': 'application/json',
            },
            json=body,
            timeout=timeout,
        )
    except requests.RequestException as exc:
        _logger.warning('Claude API call failed: %s', exc)
        raise UserError('Could not reach the Claude API: %s' % exc) from exc
    if response.status_code >= 400:
        try:
            detail = response.json().get('error', {}).get('message') or response.text
        except ValueError:
            detail = response.text
        _logger.warning('Claude API returned %s: %s', response.status_code, detail)
        raise UserError('Claude API error (%s): %s' % (response.status_code, detail))
    payload = response.json()
    if payload.get('stop_reason') == 'refusal':
        raise UserError('Claude declined this request. Please review the content and try again.')
    return ''.join(
        block.get('text', '') for block in payload.get('content', []) if block.get('type') == 'text'
    )


def _gemini(api_key, prompt, system, max_tokens, timeout):
    body = {
        'contents': [{'role': 'user', 'parts': [{'text': prompt}]}],
        'generationConfig': {'maxOutputTokens': max_tokens},
    }
    if system:
        body['systemInstruction'] = {'parts': [{'text': system}]}
    try:
        response = requests.post(
            GEMINI_API_URL % GEMINI_MODEL,
            headers={'x-goog-api-key': api_key, 'content-type': 'application/json'},
            json=body,
            timeout=timeout,
        )
    except requests.RequestException as exc:
        _logger.warning('Gemini API call failed: %s', exc)
        raise UserError('Could not reach the Gemini API: %s' % exc) from exc
    if response.status_code >= 400:
        try:
            detail = response.json().get('error', {}).get('message') or response.text
        except ValueError:
            detail = response.text
        _logger.warning('Gemini API returned %s: %s', response.status_code, detail)
        raise UserError('Gemini API error (%s): %s' % (response.status_code, detail))
    payload = response.json()
    parts = (payload.get('candidates') or [{}])[0].get('content', {}).get('parts', [])
    return ''.join(part.get('text', '') for part in parts)


def ai_parse_json(text):
    """Parse a JSON answer, tolerating code fences and stray text around it; None if not JSON."""
    text = (text or '').strip()
    if text.startswith('```'):
        text = text.strip('`')
        if text.lower().startswith('json'):
            text = text[4:]
        text = text.strip()
    try:
        return json.loads(text)
    except ValueError:
        pass
    for open_char, close_char in ('{', '}'), ('[', ']'):
        start = text.find(open_char)
        end = text.rfind(close_char)
        if start != -1 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except ValueError:
                continue
    return None


def ai_request_json(env, prompt, system='', max_tokens=16000, timeout=300):
    """ai_request_text + ai_parse_json, raising a UserError when the answer isn't JSON."""
    text = ai_request_text(env, prompt, system=system, max_tokens=max_tokens, timeout=timeout)
    data = ai_parse_json(text)
    if data is None:
        _logger.warning('Could not parse AI response as JSON: %s', (text or '')[:2000])
        raise UserError(
            'The AI response could not be understood. Please try again.\n\n'
            'Start of the response:\n%s' % (text or '')[:500]
        )
    return data


def plural(count, word, words=None):
    """'1 post', '3 posts'."""
    return '%d %s' % (count, word if count == 1 else (words or word + 's'))


def ai_job_action(records, method, title, steps_method='get_ai_job_steps', batches=None):
    """Client action that runs `method` on `records` behind the AI progress overlay.

    `batches` (a list of argument lists) calls `method` once per batch, each in its own request
    and with its own AI step in the overlay."""
    return {
        'type': 'ir.actions.client',
        'tag': 'social_manager_ai_job',
        'params': {
            'model': records._name,
            'ids': records.ids,
            'method': method,
            'steps_method': steps_method,
            'title': title,
            'batches': batches or [[]],
        },
    }


class SocialAiViewMixin(models.AbstractModel):
    """Leaves the AI buttons out of list headers while their AI feature is off or no AI key is
    set (a list header has no record whose fields an ``invisible`` could use)."""
    _name = 'social.ai.view.mixin'
    _description = 'Social Manager AI Buttons'

    # {list header button name: feature check}
    _ai_header_buttons = {}

    @api.model
    def _get_view_cache_key(self, view_id=None, view_type='form', **options):
        key = super()._get_view_cache_key(view_id, view_type, **options)
        return key + (ai_analysis_enabled(self.env), ai_recommendations_enabled(self.env))

    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == 'list':
            for name, enabled in self._ai_header_buttons.items():
                if not enabled(self.env):
                    for button in arch.xpath('./header/button[@name="%s"]' % name):
                        button.getparent().remove(button)
        return arch, view
