"""AI helpers for AI Hazard Analysis (copied from dev_management/models/dev_ai.py,
see CLAUDE.md > AI keys).

AI Hazard Analysis has no AI credentials of its own. It uses the first key it
finds, preferring Claude/Anthropic and falling back to Google Gemini:

1. Claude AI key in Settings > General Settings > Integrations (claude_ai_settings),
2. Anthropic key of the Odoo AI app (ai / ai_anthropic),
3. Google Gemini key in Settings > General Settings > Integrations,
4. Google key of the Odoo AI app.

Neither AI app is a dependency: when none is installed, or no key is set, the
AI button is hidden and an explicit call raises a friendly UserError.

Unlike dev_ai, requests here carry several photos next to the prompt.
"""
import base64
import json
import logging

import requests

from odoo.exceptions import UserError
from odoo.tools.image import image_process

_logger = logging.getLogger(__name__)

CLAUDE_API_URL = 'https://api.anthropic.com/v1/messages'
CLAUDE_MODEL = 'claude-opus-5-5'
CLAUDE_API_VERSION = '2023-06-01'
# Lets the API retry a declined request on a suitable model instead of failing.
CLAUDE_FALLBACK_BETA = 'server-side-fallback-2026-07-01'
GEMINI_MODEL = 'gemini-2.5-flash'
GEMINI_API_URL = 'https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent'

MODEL_PARAM = 'claude_ai_settings.model'


def claude_model(env):
    """The Claude model every AI request uses: the one chosen in Settings ›
    General Settings › Integrations (``claude_ai_settings.model``), else this
    app's default. Read directly so the app works without claude_ai_settings."""
    return (env['ir.config_parameter'].sudo().get_param(MODEL_PARAM) or '').strip() or CLAUDE_MODEL

KEY_PARAMS = [
    ('claude', 'claude_ai_settings.api_key'),
    ('claude', 'ai.anthropic_key'),
    ('gemini', 'claude_ai_settings.gemini_api_key'),
    ('gemini', 'ai.google_key'),
]
PROVIDER_LABELS = {'claude': 'Claude', 'gemini': 'Gemini'}

# Photos are scaled down to this longest side before they are sent: the AI
# sees no more detail beyond it, and requests stay well under the size limits.
MAX_IMAGE_SIDE = 1568
MAX_PHOTOS = 20


def ai_credentials(env):
    """(provider, api key) of the first AI key set, or (None, '') when no AI is set up."""
    params = env['ir.config_parameter'].sudo()
    for provider, param in KEY_PARAMS:
        key = (params.get_param(param) or '').strip()
        if key:
            return provider, key
    return None, ''


def ai_available(env):
    return bool(ai_credentials(env)[1])


def provider_label(env):
    return PROVIDER_LABELS.get(ai_credentials(env)[0], 'the AI')


def no_ai_message(env):
    return env._('No AI is set up. Add a Claude AI (preferred) or Google Gemini API key in '
                 'Settings > General Settings > Integrations, or in the Odoo AI app settings.')


def json_object(**properties):
    """A JSON schema for an object with these properties, all required (as structured outputs need)."""
    return {'type': 'object', 'properties': properties, 'required': list(properties),
            'additionalProperties': False}


def prepare_image(data):
    """(base64 JPEG, mimetype) of raw image bytes, scaled down for the AI."""
    try:
        data = image_process(data, size=(MAX_IMAGE_SIDE, MAX_IMAGE_SIDE), quality=85, output_format='JPEG')
    except Exception as exc:  # noqa: BLE001 - an unreadable photo is reported, not fatal
        _logger.warning('Could not prepare a photo for the AI: %s', exc)
        return None
    return base64.b64encode(data).decode(), 'image/jpeg'


def _error_detail(response):
    try:
        return response.json().get('error', {}).get('message') or response.text
    except ValueError:
        return response.text


def ai_read_images(env, prompt, images, system='', schema=None, max_tokens=16000, timeout=300):
    """Send ``prompt`` with ``images`` ([(label, base64 data, mimetype)]) to the
    configured AI and return its JSON answer as a dict, raising UserError on failure."""
    provider, api_key = ai_credentials(env)
    if not api_key:
        raise UserError(no_ai_message(env))
    if provider == 'claude':
        text = _claude(env, api_key, prompt, images, system, schema, max_tokens, timeout)
    else:
        text = _gemini(env, api_key, prompt, images, system, schema, max_tokens, timeout)
    data = parse_json(text)
    if not isinstance(data, dict):
        _logger.warning('Could not parse AI response as JSON: %s', (text or '')[:2000])
        raise UserError(env._('The AI response could not be understood. Please try again.'))
    return data


def parse_json(text):
    """Parse a JSON answer, tolerating code fences and stray text around it; None if not JSON."""
    text = (text or '').strip()
    if text.startswith('```'):
        text = text.strip('`')
        if text.lower().startswith('json'):
            text = text[4:]
    try:
        return json.loads(text)
    except ValueError:
        start, end = text.find('{'), text.rfind('}')
        if start != -1 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except ValueError:
                return None
    return None


def _claude(env, api_key, prompt, images, system, schema, max_tokens, timeout):
    content = []
    for label, data, mimetype in images:
        content.append({'type': 'text', 'text': label})
        content.append({'type': 'image', 'source': {'type': 'base64', 'media_type': mimetype, 'data': data}})
    content.append({'type': 'text', 'text': prompt})
    body = {
        'model': claude_model(env),
        'max_tokens': max_tokens,
        'messages': [{'role': 'user', 'content': content}],
        'output_config': {'effort': 'medium'},
        'fallbacks': 'default',
    }
    if system:
        body['system'] = system
    if schema:
        body['output_config']['format'] = {'type': 'json_schema', 'schema': schema}
    try:
        response = requests.post(CLAUDE_API_URL, json=body, timeout=timeout, headers={
            'x-api-key': api_key,
            'anthropic-version': CLAUDE_API_VERSION,
            'anthropic-beta': CLAUDE_FALLBACK_BETA,
            'content-type': 'application/json',
        })
    except requests.RequestException as exc:
        _logger.warning('Claude API call failed: %s', exc)
        raise UserError(env._('Could not reach the Claude API: %s', exc)) from exc
    if response.status_code >= 400:
        detail = _error_detail(response)
        _logger.warning('Claude API returned %s: %s', response.status_code, detail)
        raise UserError(env._('Claude API error (%(status)s): %(detail)s',
                              status=response.status_code, detail=detail))
    payload = response.json()
    if payload.get('stop_reason') == 'refusal':
        raise UserError(env._('Claude declined to analyse these photos.'))
    if payload.get('stop_reason') == 'max_tokens':
        raise UserError(env._("The AI's answer was cut off. Try again with fewer photos at once."))
    return ''.join(block.get('text', '') for block in payload.get('content', []) if block.get('type') == 'text')


def _gemini(env, api_key, prompt, images, system, schema, max_tokens, timeout):
    parts = []
    for label, data, mimetype in images:
        parts.append({'text': label})
        parts.append({'inline_data': {'mime_type': mimetype, 'data': data}})
    parts.append({'text': prompt})
    body = {
        'contents': [{'role': 'user', 'parts': parts}],
        'generationConfig': {'maxOutputTokens': max_tokens},
    }
    if schema:
        body['generationConfig']['responseMimeType'] = 'application/json'
    if system:
        body['systemInstruction'] = {'parts': [{'text': system}]}
    try:
        response = requests.post(GEMINI_API_URL % GEMINI_MODEL, json=body, timeout=timeout, headers={
            'x-goog-api-key': api_key, 'content-type': 'application/json',
        })
    except requests.RequestException as exc:
        _logger.warning('Gemini API call failed: %s', exc)
        raise UserError(env._('Could not reach the Gemini API: %s', exc)) from exc
    if response.status_code >= 400:
        detail = _error_detail(response)
        _logger.warning('Gemini API returned %s: %s', response.status_code, detail)
        raise UserError(env._('Gemini API error (%(status)s): %(detail)s',
                              status=response.status_code, detail=detail))
    candidate = (response.json().get('candidates') or [{}])[0]
    if candidate.get('finishReason') == 'MAX_TOKENS':
        raise UserError(env._("The AI's answer was cut off. Try again with fewer photos at once."))
    return ''.join(part.get('text', '') for part in candidate.get('content', {}).get('parts', []))
