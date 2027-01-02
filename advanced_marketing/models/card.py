import base64
import io
import logging
import secrets

from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools.misc import file_path

_logger = logging.getLogger(__name__)

WIDTH, HEIGHT = 1200, 630  # the size social networks show links in
FONT_BOLD = 'web/static/fonts/lato/Lato-Bla-webfont.ttf'
FONT_REGULAR = 'web/static/fonts/lato/Lato-Reg-webfont.ttf'
CONTENT_FIELDS = {
    'template_id', 'background_image', 'logo', 'header', 'sub_header', 'body', 'button_label', 'photo_field_id',
    'model_id',
}


class AdvancedMarketingCardTemplate(models.Model):
    _name = 'advanced.marketing.card.template'
    _description = 'Card Design'
    _order = 'sequence, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    # technical: each layout is drawn by advanced.marketing.card._draw
    layout = fields.Selection([
        ('left', "Text left, photo right"), ('center', "Centred, photo on top"), ('banner', "Text on a dark banner"),
    ], required=True, default='left')
    color_start = fields.Char("Background From", default='#5B3DB8', required=True)
    color_end = fields.Char("Background To", default='#0A6CF0', required=True)
    text_color = fields.Char(default='#FFFFFF', required=True)
    button_color = fields.Char(default='#FFC93C', required=True)


class AdvancedMarketingCard(models.Model):
    _name = 'advanced.marketing.card'
    _description = 'Marketing Card'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'advanced.marketing.merge.mixin']
    _order = 'id desc'
    _org_form_company = True

    name = fields.Char(required=True, tracking=True)
    active = fields.Boolean(default=True)
    legacy_id = fields.Integer(readonly=True, copy=False, index='btree_not_null')
    company_id = fields.Many2one(
        'res.company', required=True, default=lambda self: self.env.company, index=True)
    responsible_person_id = fields.Many2one(
        'res.users', string="Responsible Person", default=lambda self: self.env.user,
        domain="[('share', '=', False)]", tracking=True, index=True)
    campaign_id = fields.Many2one('advanced.marketing.campaign', string="Campaign", ondelete='set null', index=True)
    tag_ids = fields.Many2many('advanced.marketing.tag', string="Tags")
    model_id = fields.Many2one(
        'ir.model', string="Recipients", required=True, ondelete='cascade',
        default=lambda self: self.env['ir.model']._get('advanced.marketing.contact'),
        domain=lambda self: ['|', ('model', '=', 'advanced.marketing.contact'),
                             *self.env['advanced.marketing.audience.mixin']._audience_model_domain()])
    res_model = fields.Char(related='model_id.model', string="Recipients Model")
    audience_model = fields.Char(related='model_id.model', string="Audience Model")

    template_id = fields.Many2one(
        'advanced.marketing.card.template', string="Design", required=True, ondelete='restrict',
        default=lambda self: self.env['advanced.marketing.card.template'].search([], limit=1))
    background_image = fields.Image("Background Picture", max_width=WIDTH, max_height=HEIGHT)
    logo = fields.Image(max_width=400, max_height=400)
    header = fields.Char(default=lambda self: _("I'm going!"))
    sub_header = fields.Char(default="{{name}}")
    body = fields.Text("Text")
    button_label = fields.Char("Button")
    photo_field_id = fields.Many2one(
        'ir.model.fields', string="Recipient's Photo", ondelete='set null',
        domain="[('model_id', '=', model_id), ('ttype', '=', 'binary'), ('name', 'like', 'image')]")

    target_url = fields.Char("Link of the Card", required=True,
                             help="Where people end up when they click a shared card.")
    link_id = fields.Many2one('advanced.marketing.link', string="Tracked Link", readonly=True, copy=False,
                              ondelete='set null')
    share_text = fields.Text("Suggested Post", help="Filled in when a recipient shares their card.")
    request_title = fields.Char("Page Title", default=lambda self: _("Help us share the news"))
    request_description = fields.Text("Page Text")
    thank_you = fields.Text("Thank You Message", help="Shown once the card was shared.")
    reward_url = fields.Char("Reward Link")

    preview_image = fields.Binary("Preview", compute='_compute_preview_image')
    share_ids = fields.One2many('advanced.marketing.card.share', 'card_id', string="Personal Cards")
    mailing_ids = fields.One2many('advanced.marketing.mailing', 'card_id', string="Mailings")
    mailing_count = fields.Integer("Mailings Sent", compute='_compute_counts')
    share_count = fields.Integer("Cards", compute='_compute_counts')
    opened_count = fields.Integer("Opened", compute='_compute_counts')
    shared_count = fields.Integer("Shared", compute='_compute_counts')
    click_count = fields.Integer("Clicks", compute='_compute_counts')

    def _compute_counts(self):
        Share = self.env['advanced.marketing.card.share']
        rows = {card.id: values for card, *values in Share._read_group(
            [('card_id', 'in', self.ids)], ['card_id'],
            ['__count', 'open_date:count', 'share_date:count', 'click_count:sum'])}
        mailings = dict(self.env['advanced.marketing.mailing']._read_group(
            [('card_id', 'in', self.ids)], ['card_id'], ['__count']))
        for card in self:
            card.share_count, card.opened_count, card.shared_count, card.click_count = rows.get(card.id, (0, 0, 0, 0))
            card.mailing_count = mailings.get(card, 0)

    @api.depends(*sorted(CONTENT_FIELDS), 'template_id.layout',
                 'template_id.color_start', 'template_id.color_end', 'template_id.text_color',
                 'template_id.button_color')
    def _compute_preview_image(self):
        for card in self:
            sample = {'name': _("Alex Example"), 'email': 'alex@example.com', 'phone': False,
                      'res_model': False, 'res_id': False}
            card.preview_image = base64.b64encode(card._draw(sample))

    @api.onchange('model_id')
    def _onchange_model_id(self):
        if self.photo_field_id.model_id != self.model_id:
            self.photo_field_id = False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            # recipients' fields on the card are read as the user who designed it
            vals['sender_user_id'] = self.env.uid
        cards = super().create(vals_list)
        cards._sync_link()
        return cards

    def write(self, vals):
        if 'sender_user_id' in vals and not self.env.su:
            raise AccessError(_("This is set automatically."))
        redraw = CONTENT_FIELDS & vals.keys()
        if redraw and not self.env.su:
            if 'model_id' in vals and any(c.share_ids and c.model_id.id != vals['model_id'] for c in self.sudo()):
                raise UserError(_("The recipients can't change any more: personal cards were already made."))
        res = super().write(vals)
        if redraw:
            if not self.env.su:
                self.sudo().write({'sender_user_id': self.env.uid})
            self.sudo().share_ids.write({'image': False})
        if {'target_url', 'name', 'campaign_id', 'company_id'} & vals.keys():
            self._sync_link()
        return res

    def copy_data(self, default=None):
        return [dict(vals, name=_("%s (copy)", card.name)) for card, vals in zip(self, super().copy_data(default))]

    def _sync_link(self):
        medium = self.env['utm.mixin'].sudo()._find_or_create_record('utm.medium', 'Marketing Card')
        for card in self.sudo():
            vals = {'name': card.name, 'url': card.target_url, 'campaign_id': card.campaign_id.id,
                    'company_id': card.company_id.id}
            if card.link_id:
                card.link_id.write(vals)
            else:
                card.link_id = self.env['advanced.marketing.link'].sudo().create({
                    **vals, 'medium_id': medium.id, 'responsible_person_id': card.responsible_person_id.id})

    def _share_for(self, res_model, res_id):
        self.ensure_one()
        Share = self.env['advanced.marketing.card.share']
        share = Share.search([('card_id', '=', self.id), ('res_model', '=', res_model), ('res_id', '=', res_id)],
                             limit=1)
        return share or Share.create({'card_id': self.id, 'res_model': res_model, 'res_id': res_id})

    # ------------------------------------------------------------
    # Drawing
    # ------------------------------------------------------------

    @api.model
    def _open_image(self, data):
        try:
            return ImageOps.exif_transpose(Image.open(io.BytesIO(base64.b64decode(data)))).convert('RGBA')
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
            return None

    @api.model
    def _rgb(self, value, default):
        try:
            value = (value or default).lstrip('#')
            value = ''.join(c * 2 for c in value) if len(value) == 3 else value
            return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))
        except ValueError:
            return self._rgb(default, '#000000')

    @api.model
    def _wrap(self, draw, text, font, width, max_lines):
        lines = []
        for paragraph in (text or '').split('\n'):
            line = ''
            for word in paragraph.split():
                candidate = f'{line} {word}'.strip()
                if line and draw.textlength(candidate, font=font) > width:
                    lines.append(line)
                    line = word
                else:
                    line = candidate
            lines.append(line)
        if len(lines) > max_lines:
            lines = lines[:max_lines]
            lines[-1] += '…'
        return [line for line in lines if line]

    def _draw(self, recipient):
        """PNG of the card for one recipient (see _recipient_values)."""
        self.ensure_one()
        template = self.template_id
        start, end = self._rgb(template.color_start, '#5B3DB8'), self._rgb(template.color_end, '#0A6CF0')
        color = self._rgb(template.text_color, '#FFFFFF')
        ramp = Image.linear_gradient('L').rotate(60, expand=False).resize((WIDTH, HEIGHT))
        canvas = Image.composite(Image.new('RGBA', (WIDTH, HEIGHT), end + (255,)),
                                 Image.new('RGBA', (WIDTH, HEIGHT), start + (255,)), ramp)
        background = self.background_image and self._open_image(self.background_image)
        if background:
            canvas.alpha_composite(ImageOps.fit(background, (WIDTH, HEIGHT)))
        layout = template.layout or 'left'
        if background and layout == 'banner':
            canvas.alpha_composite(Image.new('RGBA', (WIDTH, 330), start + (215,)), (0, 300))
        draw = ImageDraw.Draw(canvas)

        photo = None
        if self.photo_field_id and recipient.get('res_model') in self.env and recipient.get('res_id'):
            record = self.env[recipient['res_model']].browse(recipient['res_id'])
            record = record.sudo() if record._name == 'advanced.marketing.contact' \
                else record.with_user(self._audience_user())
            try:
                photo = self._open_image(record[self.photo_field_id.sudo().name])
            except (AccessError, KeyError, TypeError):
                photo = None
        size = {'left': 340, 'center': 190, 'banner': 220}[layout]
        if photo or self.photo_field_id:
            spot = {'left': (WIDTH - size - 80, (HEIGHT - size) // 2), 'center': ((WIDTH - size) // 2, 40),
                    'banner': (WIDTH - size - 70, 190)}[layout]
            mask = Image.new('L', (size * 2, size * 2), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, size * 2, size * 2), fill=255)
            mask = mask.resize((size, size))
            draw.ellipse((spot[0] - 8, spot[1] - 8, spot[0] + size + 8, spot[1] + size + 8), fill=color + (255,))
            if photo:
                picture = ImageOps.fit(photo, (size, size))
            else:
                picture = Image.new('RGBA', (size, size), (242, 242, 250, 255))
                figure = ImageDraw.Draw(picture)
                figure.ellipse((size * .33, size * .18, size * .67, size * .52), fill=(169, 171, 220, 255))
                figure.ellipse((size * .16, size * .6, size * .84, size * 1.3), fill=(169, 171, 220, 255))
            canvas.paste(picture, spot, mask)
            draw = ImageDraw.Draw(canvas)
        has_photo = bool(photo or self.photo_field_id)

        centred = layout == 'center'
        x, y = {'left': (80, 90), 'center': (WIDTH // 2, 250 if has_photo else 130), 'banner': (70, 330)}[layout]
        width = WIDTH - 160 if centred or not has_photo else WIDTH - size - 240
        logo = self.logo and self._open_image(self.logo)
        if logo:
            logo.thumbnail((200, 90))
            canvas.alpha_composite(logo, (WIDTH - logo.width - 40, 30) if centred or layout == 'banner' else (x, 40))
            if layout == 'left':
                y = 160
            draw = ImageDraw.Draw(canvas)

        parts = [(self.header, FONT_BOLD, 64, 2, 1.0), (self.sub_header, FONT_BOLD, 42, 2, 0.95),
                 (self.body, FONT_REGULAR, 32, 3 if layout == 'banner' else 4, 0.9)]
        for text, font_file, font_size, max_lines, opacity in parts:
            text = self._render_merge_tags(text or '', recipient)
            if not text:
                continue
            font = ImageFont.truetype(file_path(font_file), font_size)
            shade = tuple(int(c * opacity + b * (1 - opacity)) for c, b in zip(color, start))
            for line in self._wrap(draw, text, font, width, max_lines):
                draw.text((x, y), line, font=font, fill=shade + (255,), anchor='ma' if centred else 'la')
                y += int(font_size * 1.22)
            y += 14
        if self.button_label:
            font = ImageFont.truetype(file_path(FONT_BOLD), 30)
            label = self._render_merge_tags(self.button_label, recipient)
            box = int(draw.textlength(label, font=font)) + 64
            left = x - box // 2 if centred else x
            y = min(y + 10, HEIGHT - 90)
            draw.rounded_rectangle((left, y, left + box, y + 62), 31,
                                   fill=self._rgb(template.button_color, '#FFC93C') + (255,))
            draw.text((left + box // 2, y + 31), label, font=font, fill=(42, 63, 143, 255), anchor='mm')
        output = io.BytesIO()
        canvas.convert('RGB').save(output, 'PNG', optimize=True)
        return output.getvalue()

    # ------------------------------------------------------------
    # Buttons
    # ------------------------------------------------------------

    def action_send(self):
        """Start a mailing that carries this card."""
        self.ensure_one()
        design = self.env['advanced.marketing.design']._default_design()
        design['blocks'] = [
            {'id': 'c1', 'type': 'heading', 'text': self.request_title or self.name, 'align': 'center', 'size': 28,
             'color': '#2A3F8F', 'padding': 24},
            {'id': 'c2', 'type': 'text', 'align': 'center', 'padding': 16,
             'html': "<p>Hi {{first_name|there}},</p><p>We made a card just for you. Share it with your network!</p>"},
            {'id': 'c3', 'type': 'card', 'label': _("Share your card"), 'align': 'center', 'padding': 16},
            {'id': 'c4', 'type': 'footer', 'align': 'center', 'text': '', 'padding': 24},
        ]
        context = {
            'default_channel': 'email', 'default_subject': self.name, 'default_card_id': self.id,
            'default_campaign_id': self.campaign_id.id, 'default_design': design,
        }
        if self.res_model != 'advanced.marketing.contact':
            context.update(default_audience_type='records', default_audience_model_id=self.model_id.id)
        return {
            'type': 'ir.actions.act_window', 'name': _("Send Cards"), 'res_model': 'advanced.marketing.mailing',
            'views': [(False, 'form')], 'context': context,
        }

    def _action_open_shares(self, domain=()):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('advanced_marketing.action_am_card_share')
        action['domain'] = [('card_id', '=', self.id), *domain]
        return action

    def action_open_shares(self):
        return self._action_open_shares()

    def action_open_opened(self):
        return self._action_open_shares([('open_date', '!=', False)])

    def action_open_shared(self):
        return self._action_open_shares([('share_date', '!=', False)])

    def action_open_mailings(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('advanced_marketing.action_am_email')
        action['domain'] = [('card_id', '=', self.id)]
        action['context'] = {'default_channel': 'email', 'default_card_id': self.id}
        return action


class AdvancedMarketingCardShare(models.Model):
    """The personal card of one recipient."""
    _name = 'advanced.marketing.card.share'
    _description = 'Personal Marketing Card'
    _order = 'id desc'
    _rec_name = 'recipient_name'

    card_id = fields.Many2one('advanced.marketing.card', required=True, ondelete='cascade', index=True)
    token = fields.Char(required=True, index=True, copy=False, readonly=True,
                        default=lambda self: secrets.token_urlsafe(12))
    res_model = fields.Char("Recipient Model", required=True)
    res_id = fields.Many2oneReference("Recipient Record", model_field='res_model', required=True)
    recipient_name = fields.Char("Recipient", compute='_compute_recipient_name', store=True)
    image = fields.Binary(attachment=True)
    open_date = fields.Datetime("Opened On")
    share_date = fields.Datetime("Shared On")
    click_count = fields.Integer("Clicks")
    page_url = fields.Char(compute='_compute_urls')
    image_url = fields.Char(compute='_compute_urls')
    share_url = fields.Char(compute='_compute_urls')

    legacy_id = fields.Integer(readonly=True, index='btree_not_null')

    _recipient_uniq = models.Constraint(
        'unique (card_id, res_model, res_id)', "Each recipient has one personal card.")
    _share_token_uniq = models.Constraint('unique (token)', "Card tokens are unique.")

    def _recipient(self):
        self.ensure_one()
        record = self.env[self.res_model].sudo().browse(self.res_id).exists() if self.res_model in self.env else None
        if not record:
            return {'name': '', 'email': False, 'phone': False, 'res_model': False, 'res_id': False}
        return self.card_id._recipient_values(record)

    @api.depends('res_model', 'res_id')
    def _compute_recipient_name(self):
        for share in self:
            share.recipient_name = share._recipient()['name']

    def _compute_urls(self):
        for share in self:
            base = f'{share.card_id.get_base_url()}/marketing/card/{share.token}'
            share.page_url = base
            share.image_url = f'{base}/image.png'
            share.share_url = f'{base}/go'

    def _get_image(self):
        self.ensure_one()
        if not self.image:
            self.image = base64.b64encode(self.card_id._draw(self._recipient()))
        return base64.b64decode(self.image)

    def action_open_page(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_url', 'url': self.page_url, 'target': 'new'}
