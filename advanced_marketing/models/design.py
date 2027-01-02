import base64
import binascii
import json
import re
from html import escape

from markupsafe import Markup

from odoo import _, api, models
from odoo.exceptions import UserError
from odoo.tools import html_sanitize, is_html_empty
from odoo.tools.mimetypes import guess_mimetype

COLOR = re.compile(r'^#[0-9a-fA-F]{3,8}$')
FONTS = {
    'sans': "Arial, Helvetica, sans-serif",
    'modern': "'Segoe UI', Roboto, Helvetica, Arial, sans-serif",
    'serif': "Georgia, 'Times New Roman', serif",
    'mono': "'Courier New', Courier, monospace",
}
ALIGNS = ('left', 'center', 'right')
SOCIAL_NETWORKS = {
    'facebook': ("Facebook", '#0A6CF0'), 'instagram': ("Instagram", '#FF5A6E'), 'x': ("X", '#2A3F8F'),
    'linkedin': ("LinkedIn", '#0A6CF0'), 'youtube': ("YouTube", '#FF5A6E'), 'tiktok': ("TikTok", '#2A3F8F'),
    'website': ("Website", '#14A3A3'),
}
IMAGE_TYPES = ('image/png', 'image/jpeg', 'image/gif', 'image/webp')
MAX_IMAGE_SIZE = 5 * 1024 * 1024
DEFAULT_SETTINGS = {
    'background': '#F2F2FA', 'content_background': '#FFFFFF', 'text_color': '#333A56',
    'link_color': '#0A6CF0', 'font': 'modern', 'width': 600, 'radius': 12,
}


class AdvancedMarketingDesign(models.AbstractModel):
    """Turns a design (the JSON made in the email designer) into email-safe
    HTML: tables and inline styles only, so it looks right in every mail client.

    The designer draws the same blocks in the browser
    (static/src/designer/designer.js). A new block type goes in both places.
    """
    _name = 'advanced.marketing.design'
    _description = 'Email Design Renderer'

    @api.model
    def _default_design(self):
        return {
            'version': 1,
            'settings': dict(DEFAULT_SETTINGS),
            'blocks': [
                {'id': 'b1', 'type': 'heading', 'text': "Your headline goes here", 'align': 'left',
                 'size': 28, 'color': '#2A3F8F', 'padding': 24},
                {'id': 'b2', 'type': 'text', 'html': "<p>Hi {{first_name|there}},</p><p>Write your message here.</p>",
                 'align': 'left', 'padding': 16},
                {'id': 'b3', 'type': 'button', 'label': "Find out more", 'url': '', 'align': 'left',
                 'background': '#0A6CF0', 'color': '#FFFFFF', 'radius': 8, 'padding': 16},
                {'id': 'b4', 'type': 'footer', 'text': '', 'align': 'center', 'padding': 24},
            ],
        }

    # ------------------------------------------------------------
    # Value helpers: a design comes from the browser, so nothing in it is trusted
    # ------------------------------------------------------------

    @api.model
    def _color(self, value, default):
        return value if isinstance(value, str) and COLOR.match(value) else default

    @api.model
    def _number(self, value, default, low, high):
        try:
            return max(low, min(high, int(value)))
        except (TypeError, ValueError):
            return default

    @api.model
    def _url(self, value):
        """Only web, mail, phone and merge tag addresses."""
        value = (value or '').strip() if isinstance(value, str) else ''
        if not value:
            return ''
        if re.match(r'^(https?://|mailto:|tel:|sms:|/web/image/|/web/content/|\{\{)', value, re.I):
            return value
        return '' if re.match(r'^[a-z][a-z0-9+.-]*:', value, re.I) else f'https://{value}'

    @api.model
    def _html(self, value):
        return str(html_sanitize(value or '', sanitize_tags=True, sanitize_attributes=True, sanitize_style=True,
                                 sanitize_form=True, sanitize_conditional_comments=True, strip_classes=True))

    @api.model
    def _clean(self, design):
        """What gets stored: the designer shows the HTML of blocks to other users."""
        if not isinstance(design, dict):
            return design
        design = json.loads(json.dumps(design))
        for block in self._blocks(design):
            if 'html' in block:
                block['html'] = self._html(block['html'])
        return design

    @api.model
    def _blocks(self, design):
        for block in (design or {}).get('blocks') or []:
            if not isinstance(block, dict):
                continue
            yield block
            if block.get('type') == 'columns':
                for column in block.get('columns') or []:
                    if isinstance(column, dict):
                        yield from self._blocks(column)

    @api.model
    def _has_block(self, design, block_type):
        return any(block.get('type') == block_type for block in self._blocks(design))

    @api.model
    def _is_empty(self, design):
        """Nothing worth sending: only spacing and a footer."""
        for block in self._blocks(design):
            kind = block.get('type')
            if (kind == 'heading' and (block.get('text') or '').strip()
                    or kind in ('text', 'html') and not is_html_empty(block.get('html') or '')
                    or kind in ('image', 'video') and block.get('src')
                    or kind == 'card'):
                return False
        return True

    # ------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------

    @api.model
    def _render(self, design, company=None):
        """Body of the email. `{{...}}` merge tags are left in place; they are
        filled in per recipient when sending."""
        design = design if isinstance(design, dict) else {}
        company = company or self.env.company
        style = {**DEFAULT_SETTINGS, **(design.get('settings') or {})}
        settings = {
            'background': self._color(style['background'], DEFAULT_SETTINGS['background']),
            'content_background': self._color(style['content_background'], '#FFFFFF'),
            'text_color': self._color(style['text_color'], DEFAULT_SETTINGS['text_color']),
            'link_color': self._color(style['link_color'], DEFAULT_SETTINGS['link_color']),
            'font': FONTS.get(style['font'], FONTS['modern']),
            'width': self._number(style['width'], 600, 320, 900),
            'radius': self._number(style['radius'], 12, 0, 40),
        }
        blocks = list(design.get('blocks') or [])
        # every marketing email must say who sends it and how to unsubscribe
        if not self._has_block(design, 'footer'):
            blocks.append({'type': 'footer', 'align': 'center', 'padding': 24})
        rows = ''.join(self._render_block(block, settings, settings['width'], company)
                       for block in blocks if isinstance(block, dict))
        return Markup(
            '<table role="presentation" width="100%%" cellpadding="0" cellspacing="0" border="0" '
            'bgcolor="%(background)s" style="background-color:%(background)s;border-collapse:collapse;">'
            '<tr><td align="center" style="padding:24px 12px;">'
            '<table role="presentation" width="%(width)s" cellpadding="0" cellspacing="0" border="0" '
            'bgcolor="%(content_background)s" style="width:100%%;max-width:%(width)spx;'
            'background-color:%(content_background)s;border-radius:%(radius)spx;border-collapse:separate;'
            'font-family:%(font)s;color:%(text_color)s;">%(rows)s</table></td></tr></table>'
        ) % {**settings, 'rows': Markup(rows)}

    @api.model
    def _render_block(self, block, settings, width, company):
        render = {
            'heading': self._render_heading, 'text': self._render_text, 'image': self._render_image,
            'button': self._render_button, 'divider': self._render_divider, 'spacer': self._render_spacer,
            'columns': self._render_columns, 'social': self._render_social, 'html': self._render_html,
            'video': self._render_video, 'card': self._render_card, 'footer': self._render_footer,
        }.get(block.get('type'))
        if not render:
            return ''
        padding = self._number(block.get('padding'), 16, 0, 80)
        side = min(24, max(padding, 12)) if block.get('type') not in ('image',) or padding else 0
        align = block.get('align') if block.get('align') in ALIGNS else 'left'
        background = self._color(block.get('background_color'), '')
        content = render(block, settings, width - 2 * side, align, company)
        return (
            f'<tr><td align="{align}" {f"bgcolor={chr(34)}{background}{chr(34)}" if background else ""} '
            f'style="padding:{padding}px {side}px;text-align:{align};'
            f'{f"background-color:{background};" if background else ""}">{content}</td></tr>')

    def _render_heading(self, block, settings, width, align, company):
        size = self._number(block.get('size'), 28, 14, 60)
        color = self._color(block.get('color'), settings['text_color'])
        text = escape(block.get('text') or '').replace('\n', '<br/>')
        return (f'<h2 style="margin:0;font-family:{settings["font"]};font-size:{size}px;line-height:1.25;'
                f'font-weight:bold;color:{color};">{text}</h2>')

    def _render_text(self, block, settings, width, align, company):
        size = self._number(block.get('size'), 16, 10, 32)
        color = self._color(block.get('color'), settings['text_color'])
        html = self._html(block.get('html'))
        html = re.sub(r'<a (?![^>]*style=)', f'<a style="color:{settings["link_color"]};" ', html)
        html = re.sub(r'<p>', '<p style="margin:0 0 12px 0;">', html)
        return f'<div style="font-family:{settings["font"]};font-size:{size}px;line-height:1.55;color:{color};">{html}</div>'

    def _render_html(self, block, settings, width, align, company):
        return self._html(block.get('html'))

    def _image(self, src, alt, width, radius=0):
        return (f'<img src="{escape(src)}" alt="{escape(alt or "")}" width="{width}" '
                f'style="display:inline-block;width:100%;max-width:{width}px;height:auto;border:0;'
                f'border-radius:{radius}px;"/>')

    def _linked(self, content, url):
        url = self._url(url)
        return f'<a href="{escape(url)}" style="text-decoration:none;">{content}</a>' if url else content

    def _render_image(self, block, settings, width, align, company):
        src = self._url(block.get('src'))
        if not src:
            return ''
        share = self._number(block.get('width'), 100, 10, 100)
        image = self._image(src, block.get('alt'), int(width * share / 100), self._number(block.get('radius'), 0, 0, 60))
        return self._linked(image, block.get('url'))

    def _render_video(self, block, settings, width, align, company):
        src = self._url(block.get('src'))
        label = escape(block.get('label') or _("Watch the video"))
        button = (f'<div style="padding-top:10px;font-size:16px;font-weight:bold;color:{settings["link_color"]};">'
                  f'&#9654; {label}</div>')
        image = self._image(src, block.get('alt') or label, width, 8) if src else ''
        return self._linked(image + button, block.get('url'))

    def _render_button(self, block, settings, width, align, company):
        background = self._color(block.get('background'), settings['link_color'])
        color = self._color(block.get('color'), '#FFFFFF')
        radius = self._number(block.get('radius'), 8, 0, 40)
        label = escape(block.get('label') or '')
        url = self._url(block.get('url'))
        if not label or not url:
            return ''
        return (
            f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" align="{align}" '
            f'style="border-collapse:separate;"><tr><td align="center" bgcolor="{background}" '
            f'style="border-radius:{radius}px;background-color:{background};">'
            f'<a href="{escape(url)}" style="display:inline-block;padding:13px 26px;font-family:{settings["font"]};'
            f'font-size:16px;font-weight:bold;color:{color};text-decoration:none;border-radius:{radius}px;">{label}</a>'
            f'</td></tr></table>')

    def _render_divider(self, block, settings, width, align, company):
        color = self._color(block.get('color'), '#D9DBEE')
        return f'<div style="border-top:1px solid {color};font-size:0;line-height:0;">&nbsp;</div>'

    def _render_spacer(self, block, settings, width, align, company):
        height = self._number(block.get('height'), 24, 4, 120)
        return f'<div style="height:{height}px;line-height:{height}px;font-size:0;">&nbsp;</div>'

    def _render_columns(self, block, settings, width, align, company):
        columns = [c for c in (block.get('columns') or []) if isinstance(c, dict)][:3]
        if not columns:
            return ''
        share = width // len(columns)
        cells = ''
        for column in columns:
            rows = ''.join(
                self._render_block(inner, settings, share, company) for inner in (column.get('blocks') or [])
                if isinstance(inner, dict) and inner.get('type') not in ('columns', 'footer'))
            # inline-block columns stack by themselves on a phone
            cells += (
                f'<!--[if mso]><td width="{share}" valign="top"><![endif]-->'
                f'<div style="display:inline-block;width:100%;max-width:{share}px;vertical-align:top;">'
                f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">{rows}</table></div>'
                f'<!--[if mso]></td><![endif]-->')
        return (f'<!--[if mso]><table role="presentation" width="100%"><tr><![endif]--><div style="font-size:0;">'
                f'{cells}</div><!--[if mso]></tr></table><![endif]-->')

    def _render_social(self, block, settings, width, align, company):
        buttons = []
        for link in block.get('links') or []:
            network = SOCIAL_NETWORKS.get(isinstance(link, dict) and link.get('network'))
            url = self._url(link.get('url')) if network else ''
            if url:
                buttons.append(
                    f'<a href="{escape(url)}" style="display:inline-block;margin:4px;padding:7px 14px;'
                    f'font-family:{settings["font"]};font-size:13px;font-weight:bold;color:#FFFFFF;'
                    f'background-color:{network[1]};border-radius:16px;text-decoration:none;">{network[0]}</a>')
        return ''.join(buttons)

    def _render_card(self, block, settings, width, align, company):
        """The recipient's own marketing card: see advanced.marketing.mailing._recipient_urls."""
        label = escape(block.get('label') or _("Share your card"))
        image = (f'<img src="{{{{card_image_url}}}}" alt="{label}" width="{width}" '
                 f'style="display:block;width:100%;max-width:{width}px;height:auto;border:0;border-radius:12px;"/>')
        return (f'<a href="{{{{card_url}}}}" style="text-decoration:none;">{image}'
                f'<div style="padding-top:12px;font-family:{settings["font"]};font-size:16px;font-weight:bold;'
                f'color:{settings["link_color"]};">{label}</div></a>')

    def _render_footer(self, block, settings, width, align, company):
        partner = company.sudo().partner_id
        address = ', '.join(part for part in (
            partner.street, partner.city, partner.state_id.code, partner.zip, partner.country_id.name) if part)
        text = escape(block.get('text') or '').replace('\n', '<br/>')
        lines = [text] if text else []
        lines.append(f'<strong>{escape(company.name)}</strong>' + (f'<br/>{escape(address)}' if address else ''))
        lines.append(
            f'<a href="{{{{unsubscribe_url}}}}" style="color:{settings["link_color"]};">{escape(_("Unsubscribe or change preferences"))}</a>'
            f' &nbsp;|&nbsp; <a href="{{{{view_url}}}}" style="color:{settings["link_color"]};">{escape(_("View in browser"))}</a>')
        color = self._color(block.get('color'), '#6B6FA8')
        return (f'<div style="font-family:{settings["font"]};font-size:12px;line-height:1.6;color:{color};">'
                f'{"<br/><br/>".join(lines)}</div>')

    @api.model
    def _document(self, body, preview_text=''):
        """A full HTML document around a rendered body."""
        preheader = (f'<div style="display:none;max-height:0;overflow:hidden;opacity:0;">{escape(preview_text)}'
                     f'{"&#847;&zwnj;&nbsp;" * 60}</div>') if preview_text else ''
        return (
            '<!DOCTYPE html><html><head><meta charset="utf-8"/>'
            '<meta name="viewport" content="width=device-width, initial-scale=1"/></head>'
            f'<body style="margin:0;padding:0;">{preheader}{body}</body></html>')

    # ------------------------------------------------------------
    # Designer calls
    # ------------------------------------------------------------

    def _check_designer_access(self):
        if not self.env.user.has_group('advanced_marketing.group_am_user'):
            raise UserError(_("You need access to Marketing Manager to design emails."))

    @api.model
    def render_preview(self, design, preview_text=''):
        """The finished email with sample values, for the designer's preview."""
        self._check_designer_access()
        html = str(self._render(design))
        sample = {'first_name': _("Alex"), 'name': _("Alex Example"), 'email': 'alex@example.com',
                  'phone': '', 'company': self.env.company.name, 'unsubscribe_url': '#', 'view_url': '#',
                  'card_url': '#', 'card_image_url': '/advanced_marketing/static/description/card_sample.png'}
        from .audience_mixin import MERGE_TAG
        html = MERGE_TAG.sub(
            lambda m: escape(sample.get(m.group(1)) or (m.group(2) or '').strip() or f'[{m.group(1)}]'), html)
        return self._document(html, preview_text or '')

    @api.model
    def upload_image(self, name, data):
        """Store a picture for use in emails. Returns its address."""
        self._check_designer_access()
        try:
            content = base64.b64decode(data or '', validate=True)
        except (binascii.Error, ValueError) as error:
            raise UserError(_("This picture could not be read.")) from error
        if len(content) > MAX_IMAGE_SIZE:
            raise UserError(_("Pictures in emails can be 5 MB at most. Use a smaller version."))
        mimetype = guess_mimetype(content)
        if mimetype not in IMAGE_TYPES:
            raise UserError(_("Use a PNG, JPEG, GIF or WebP picture."))
        # public: recipients' mail clients load it without logging in
        attachment = self.env['ir.attachment'].sudo().create({
            'name': (name or 'image')[:120], 'raw': content, 'mimetype': mimetype, 'public': True,
            'res_model': 'advanced.marketing.mailing', 'res_id': 0})
        return f'/web/image/{attachment.id}'
