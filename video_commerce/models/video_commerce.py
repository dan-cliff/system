import re
import secrets
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Domain
from odoo.http import request

CODE_ALPHABET = 'abcdefghjkmnpqrstuvwxyz23456789'
CODE_RE = re.compile(r'^[a-z0-9][a-z0-9-]{2,39}$')
YOUTUBE_ID_RE = re.compile(
    r'(?:youtu\.be/|youtube(?:-nocookie)?\.com/(?:watch\?(?:[^#\s]*&)?v=|shorts/|live/|embed/|v/))'
    r'([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])')

# First and last line of the block in a YouTube description, so that updating it
# replaces the old block and nothing else.
BLOCK_START = '▼ Shop this video ▼'
BLOCK_END = '▲ Shop this video ▲'
BLOCK_RE = re.compile(re.escape(BLOCK_START) + r'.*?' + re.escape(BLOCK_END), re.DOTALL)
YOUTUBE_DESCRIPTION_LIMIT = 5000

# Where the last video a visitor came from is remembered.
VISITOR_KEY = 'video_commerce'
ATTRIBUTION_PARAM = 'video_commerce.attribution_days'
ATTRIBUTION_DAYS = 30

DISCOUNT_FIELDS = {'discount_code', 'discount_percent', 'discount_until', 'discount_featured_only'}


class VideoCommerce(models.Model):
    _name = 'video.commerce'
    _description = 'Shoppable Video'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'
    _check_company_auto = True
    _org_parent_field = 'production_id'

    name = fields.Char(string='Title', required=True, tracking=True)
    active = fields.Boolean(default=True, tracking=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True, index=True, tracking=True,
        default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id')
    # Choosing a production needs access to Video Production.
    production_id = fields.Many2one(
        'video.production', string='Production', ondelete='set null', copy=False, index='btree_not_null',
        check_company=True, tracking=True, groups='video_production.group_video_production_user',
        help='The production of this video in Video Production, if it has one. Its purchase orders count '
             'towards the cost of the video.')
    youtube_url = fields.Char(
        string='YouTube URL', compute='_compute_youtube_url', store=True, readonly=False, copy=False,
        tracking=True,
        help="Taken from the production's metadata once the video is online, or paste it here.")
    youtube_video_id = fields.Char(
        string='YouTube Video ID', compute='_compute_youtube_video_id', store=True)
    thumbnail_url = fields.Char(compute='_compute_thumbnail_url')

    # ── Products and links ─────────────────────────────────────────────────
    product_line_ids = fields.One2many('video.commerce.product', 'video_id', string='Products', copy=True)
    website_id = fields.Many2one(
        'website', string='Website', compute='_compute_website_id', store=True, readonly=False,
        domain="[('company_id', '=', company_id)]", help='The shop the links lead to.')
    link_code = fields.Char(
        string='Link Name', required=True, copy=False, tracking=True,
        default=lambda self: self._new_link_code(),
        help='The last part of the tracked link. Links already shared stop working when it changes.')
    link_url = fields.Char(string='Tracked Link', compute='_compute_link_url')
    show_on_product_pages = fields.Boolean(
        default=True,
        help='Show the video on the shop page of each of its products. Turn it off until the video is '
             'public on YouTube.')
    description_block = fields.Text(string='Links for the Description', compute='_compute_description_block')

    # ── Discount code ──────────────────────────────────────────────────────
    discount_code = fields.Char(copy=False, tracking=True, help='What customers type in, e.g. BOWL10.')
    discount_percent = fields.Float(string='Discount (%)', default=10.0, tracking=True)
    discount_until = fields.Date(
        string='Valid Until', copy=False, tracking=True,
        help='The last day the code works. Leave empty for no end date.')
    discount_featured_only = fields.Boolean(
        string='Only Products in the Video', help='Otherwise the code discounts the whole order.')
    loyalty_program_id = fields.Many2one(
        'loyalty.program', string='Discount Program', readonly=True, copy=False, ondelete='set null',
        index='btree_not_null')

    # ── Results ────────────────────────────────────────────────────────────
    visit_ids = fields.One2many('video.commerce.visit', 'video_id', string='Clicks')
    click_count = fields.Integer(string='Link Clicks', compute='_compute_click_count')
    sale_order_ids = fields.One2many('sale.order', 'video_commerce_id', string='Sales Orders')
    order_count = fields.Integer(string='Orders', compute='_compute_sales', store=True)
    sales_total = fields.Monetary(
        string='Sales', compute='_compute_sales', store=True,
        help='Confirmed orders that came from this video, before tax and delivery.')
    featured_sales_total = fields.Monetary(
        string='Sales of Featured Products', compute='_compute_sales', store=True,
        help='The part of the sales that is for the products in the video.')
    cost_of_goods = fields.Monetary(
        compute='_compute_sales', store=True,
        help="An estimate: the quantities ordered at the products' cost.")
    purchase_cost = fields.Monetary(
        string='Purchase Orders', compute='_compute_purchase_cost', store=True,
        help="The production's confirmed purchase orders, before tax.")
    other_cost = fields.Monetary(
        string='Other Costs', tracking=True, copy=False,
        help='Anything else the video cost, such as your time, props and travel.')
    other_income = fields.Monetary(
        tracking=True, copy=False,
        help='Income that is not shop sales, such as sponsorship or affiliate commission.')
    net_result = fields.Monetary(
        compute='_compute_net_result', store=True,
        help='Sales and other income, less the cost of goods and of making the video.')

    _link_code_unique = models.Constraint('UNIQUE (link_code)', 'Another video already uses this link name.')
    _production_unique = models.UniqueIndex(
        '(production_id) WHERE production_id IS NOT NULL AND active',
        'This production already has a shoppable video.')
    _youtube_unique = models.UniqueIndex(
        '(company_id, youtube_video_id) WHERE youtube_video_id IS NOT NULL AND active',
        'This YouTube video has already been added.')
    _discount_percent_range = models.Constraint(
        'CHECK (discount_percent > 0 AND discount_percent <= 100)',
        'The discount must be more than 0% and at most 100%.')

    # ── Computes ───────────────────────────────────────────────────────────
    @api.model
    def _new_link_code(self):
        while True:
            code = ''.join(secrets.choice(CODE_ALPHABET) for _i in range(6))
            if not self.sudo().with_context(active_test=False).search_count([('link_code', '=', code)], limit=1):
                return code

    @api.depends('production_id.metadata_ids.youtube_url', 'production_id.metadata_ids.youtube_video_id')
    def _compute_youtube_url(self):
        for video in self:
            url = video.youtube_url
            if not url:
                for metadata in video.production_id.metadata_ids:
                    url = metadata.youtube_url or (
                        metadata.youtube_video_id and f'https://www.youtube.com/watch?v={metadata.youtube_video_id}')
                    # Metadata can also be for a video on another platform.
                    url = url if YOUTUBE_ID_RE.search(url or '') else False
                    if url:
                        break
            video.youtube_url = url or False

    @api.depends('youtube_url')
    def _compute_youtube_video_id(self):
        for video in self:
            match = YOUTUBE_ID_RE.search(video.youtube_url or '')
            video.youtube_video_id = match.group(1) if match else False

    @api.depends('youtube_video_id')
    def _compute_thumbnail_url(self):
        for video in self:
            video.thumbnail_url = (
                f'https://i.ytimg.com/vi/{video.youtube_video_id}/mqdefault.jpg' if video.youtube_video_id else False)

    @api.depends('company_id')
    def _compute_website_id(self):
        for video in self:
            if video.website_id.company_id != video.company_id:
                video.website_id = self.env['website'].sudo().search(
                    [('company_id', '=', video.company_id.id)], limit=1)

    @api.depends('link_code', 'website_id.domain')
    def _compute_link_url(self):
        for video in self:
            video.link_url = f'{video.get_base_url()}{video._link_path()}' if video.link_code else False

    def _link_path(self, product=None):
        self.ensure_one()
        return f'/v/{self.link_code}/{product.id}' if product else f'/v/{self.link_code}'

    @api.depends('link_url', 'product_line_ids.product_tmpl_id.name', 'product_line_ids.sequence',
                 'product_line_ids.timestamp', 'loyalty_program_id.active', 'discount_code',
                 'discount_percent', 'discount_until', 'discount_featured_only')
    def _compute_description_block(self):
        for video in self:
            if not video.link_url:
                video.description_block = False
                continue
            lines = [BLOCK_START, _('Everything in this video: %s', video.link_url)]
            for line in video.product_line_ids.sorted(lambda l: (l.sequence, l._origin.id)):
                if not line.product_tmpl_id:
                    continue
                name = line.product_tmpl_id.name
                if line.timestamp:
                    name = f'{name} ({line.timestamp})'
                lines.append(f'• {name}: {video.get_base_url()}{video._link_path(line.product_tmpl_id._origin)}')
            if video._discount_is_valid():
                lines.append(video._discount_text())
            lines.append(BLOCK_END)
            # YouTube refuses descriptions with angle brackets.
            video.description_block = '\n'.join(lines).replace('<', '').replace('>', '')

    def _discount_is_valid(self):
        self.ensure_one()
        program = self.sudo().loyalty_program_id
        return bool(program.active and (not program.date_to or program.date_to >= fields.Date.context_today(self)))

    def _discount_text(self):
        self.ensure_one()
        values = {'code': self.discount_code, 'percent': f'{self.discount_percent:g}%'}
        if self.discount_featured_only:
            text = _('Use code %(code)s for %(percent)s off the products in this video', **values)
        else:
            text = _('Use code %(code)s for %(percent)s off your order', **values)
        if self.discount_until:
            text = _('%(text)s until %(date)s', text=text, date=self.discount_until.strftime('%d/%m/%Y'))
        return f'{text}.'

    @api.depends('visit_ids.count')
    def _compute_click_count(self):
        counts = dict(self.env['video.commerce.visit'].sudo()._read_group(
            [('video_id', 'in', self.ids)], ['video_id'], ['count:sum']))
        for video in self:
            video.click_count = counts.get(video._origin, 0)

    @api.depends('sale_order_ids.state', 'sale_order_ids.currency_id', 'sale_order_ids.order_line.price_subtotal',
                 'sale_order_ids.order_line.product_uom_qty', 'sale_order_ids.order_line.product_id',
                 'product_line_ids.product_tmpl_id', 'company_id')
    def _compute_sales(self):
        for video in self:
            company = video.company_id
            featured = video.product_line_ids.product_tmpl_id
            orders = video.sale_order_ids.filtered(lambda o: o.state == 'sale')
            sales = featured_sales = cost = 0.0
            for order in orders:
                date = order.date_order or fields.Date.today()
                for line in order.order_line:
                    if line.display_type or line.is_delivery or line.is_downpayment:
                        continue
                    amount = order.currency_id._convert(line.price_subtotal, company.currency_id, company, date)
                    sales += amount
                    if line.product_id.product_tmpl_id in featured:
                        featured_sales += amount
                    cost += video._order_line_cost(line, date)
            video.order_count = len(orders)
            video.sales_total = sales
            video.featured_sales_total = featured_sales
            video.cost_of_goods = cost

    def _order_line_cost(self, line, date):
        """Cost of a sales order line, in the company currency."""
        company = self.company_id
        if 'purchase_price' in line._fields:  # Sales margins: the cost at the time of the sale
            return line.currency_id._convert(
                line.purchase_price * line.product_uom_qty, company.currency_id, company, date)
        product = line.product_id.with_company(company)
        if not product:
            return 0.0
        quantity = line.product_uom_id._compute_quantity(line.product_uom_qty, product.uom_id)
        return product.standard_price * quantity

    @api.depends('production_id.purchase_order_ids.state', 'production_id.purchase_order_ids.amount_untaxed',
                 'production_id.purchase_order_ids.currency_id', 'company_id')
    def _compute_purchase_cost(self):
        for video in self:
            company = video.company_id
            video.purchase_cost = sum(
                order.currency_id._convert(
                    order.amount_untaxed, company.currency_id, company, order.date_order or fields.Date.today())
                for order in video.production_id.purchase_order_ids if order.state in ('purchase', 'done'))

    @api.depends('sales_total', 'cost_of_goods', 'purchase_cost', 'other_cost', 'other_income')
    def _compute_net_result(self):
        for video in self:
            video.net_result = (
                video.sales_total + video.other_income
                - video.cost_of_goods - video.purchase_cost - video.other_cost)

    # ── Checks ─────────────────────────────────────────────────────────────
    @api.onchange('production_id')
    def _onchange_production_id(self):
        if self.production_id and not self.name:
            self.name = self.production_id.name

    @api.onchange('link_code')
    def _onchange_link_code(self):
        if self.link_code:
            self.link_code = re.sub(r'[^a-z0-9]+', '-', self.link_code.lower()).strip('-')

    @api.constrains('link_code')
    def _check_link_code(self):
        for video in self:
            if not CODE_RE.match(video.link_code or ''):
                raise ValidationError(_(
                    'The link name must be 3 to 40 lowercase letters, numbers and dashes, e.g. walnut-bowl.'))

    @api.constrains('youtube_url')
    def _check_youtube_url(self):
        for video in self:
            if video.youtube_url and not YOUTUBE_ID_RE.search(video.youtube_url):
                raise ValidationError(_(
                    '"%s" is not a link to a YouTube video. Use one like https://youtu.be/dQw4w9WgXcQ.',
                    video.youtube_url))

    @api.constrains('website_id', 'company_id')
    def _check_website_company(self):
        for video in self:
            if video.website_id and video.website_id.sudo().company_id != video.company_id:
                raise ValidationError(_('Choose a website of %s.', video.company_id.name))

    # ── ORM ────────────────────────────────────────────────────────────────
    def write(self, vals):
        if DISCOUNT_FIELDS & set(vals) and any(video.sudo().loyalty_program_id for video in self):
            raise UserError(_('Stop the discount code before changing it.'))
        if 'loyalty_program_id' in vals and not self.env.su:
            raise AccessError(_('Use Create Discount Code instead.'))
        return super().write(vals)

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and any(vals.get('loyalty_program_id') for vals in vals_list):
            raise AccessError(_('Use Create Discount Code instead.'))
        return super().create(vals_list)

    def unlink(self):
        programs = self.sudo().loyalty_program_id
        result = super().unlink()
        programs.action_archive()  # nobody would know what the code is for
        return result

    # ── Discount code ──────────────────────────────────────────────────────
    def _check_discount_permission(self):
        if not self.env.su and not self.env.user.has_group('video_commerce.group_video_commerce_discount'):
            raise AccessError(_('You are not allowed to create or stop discount codes for videos.'))
        self.check_access('read')

    def action_create_discount(self):
        self.ensure_one()
        self._check_discount_permission()
        video = self.sudo()
        if video.loyalty_program_id:
            raise UserError(_('This video already has a discount code.'))
        code = (video.discount_code or '').strip()
        if not code:
            raise UserError(_('Enter the discount code first, e.g. BOWL10.'))
        if video.discount_until and video.discount_until < fields.Date.context_today(self):
            raise UserError(_('The last day of the discount code is in the past.'))
        if video.discount_featured_only and not video.product_line_ids:
            raise UserError(_('Add the products in the video first.'))
        video.discount_code = code
        video.loyalty_program_id = self.env['loyalty.program'].sudo().with_company(video.company_id).create({
            'name': _('Video: %s', video.name),
            'program_type': 'promo_code',
            'applies_on': 'current',
            'trigger': 'with_code',
            'company_id': video.company_id.id,
            'currency_id': video.currency_id.id,
            'date_to': video.discount_until,
            'rule_ids': [(0, 0, {'mode': 'with_code', 'code': code, 'minimum_qty': 0})],
            'reward_ids': [(0, 0, {
                'reward_type': 'discount',
                'discount_mode': 'percent',
                'discount': video.discount_percent,
                **video._discount_scope(),
            })],
        })
        return True

    def _discount_scope(self):
        """What the reward discounts; a domain, so that new variants are included."""
        self.ensure_one()
        if not self.discount_featured_only:
            return {'discount_applicability': 'order'}
        return {
            'discount_applicability': 'specific',
            'discount_product_domain': repr([
                ('product_tmpl_id', 'in', sorted(self.product_line_ids.product_tmpl_id.ids))]),
        }

    def _sync_discount_products(self):
        for video in self.sudo():
            # Without products the discount would apply to everything.
            if video.loyalty_program_id and video.discount_featured_only and video.product_line_ids:
                video.loyalty_program_id.reward_ids.write(video._discount_scope())

    def action_stop_discount(self):
        self.ensure_one()
        self._check_discount_permission()
        video = self.sudo()
        program = video.loyalty_program_id
        video.loyalty_program_id = False
        program.action_archive()
        return True

    # ── YouTube description ────────────────────────────────────────────────
    def _merge_description(self, description):
        """``description`` with this video's block in place of the old one, or at the end."""
        self.ensure_one()
        description = description or ''
        block = self.description_block
        if BLOCK_RE.search(description):
            merged = BLOCK_RE.sub(lambda _match: block, description, count=1)
        else:
            merged = f'{description.rstrip()}\n\n{block}'.lstrip()
        if len(merged) > YOUTUBE_DESCRIPTION_LIMIT:
            raise UserError(_(
                'With the links the description is %(length)s characters. YouTube allows %(limit)s: shorten '
                'the description or remove some products.',
                length=len(merged), limit=YOUTUBE_DESCRIPTION_LIMIT))
        return merged

    def action_add_to_metadata(self):
        """Put the links in the description Video Production keeps for this video."""
        self.ensure_one()
        self.check_access('write')
        if not self.production_id:
            raise UserError(_('Choose the production of this video first.'))
        metadata = self.production_id.metadata_ids[:1]
        description = self._merge_description(metadata.youtube_description)
        if metadata:
            metadata.youtube_description = description
        else:
            metadata = self.env['video.metadata'].create({
                'production_id': self.production_id.id,
                'youtube_title': self.name[:100],
                'youtube_description': description,
            })
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': _("The links are in the description in the production's metadata."),
            },
        }

    # ── Buttons ────────────────────────────────────────────────────────────
    def action_open_page(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_url', 'url': self.link_url, 'target': 'new'}

    def action_view_orders(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Orders from %s', self.name),
            'res_model': 'sale.order',
            'view_mode': 'list,form',
            'domain': [('video_commerce_id', '=', self.id), ('state', '=', 'sale')],
            'context': {'create': False},
        }

    def action_view_clicks(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Clicks on %s', self.name),
            'res_model': 'video.commerce.visit',
            'view_mode': 'graph,pivot,list,form',
            'domain': [('video_id', '=', self.id)],
        }

    # ── Visitors ───────────────────────────────────────────────────────────
    @api.model
    def _attribution_days(self):
        value = self.env['ir.config_parameter'].sudo().get_param(ATTRIBUTION_PARAM)
        try:
            return max(int(value), 1)
        except (TypeError, ValueError):
            return ATTRIBUTION_DAYS

    def _remember_visitor(self):
        """Remember that the visitor of the current request came from this video.

        For this visit in the session; for later visits in a cookie, which Odoo only
        sets when the visitor accepts optional cookies.
        """
        self.ensure_one()
        now = fields.Datetime.now()
        request.session[VISITOR_KEY] = {'code': self.link_code, 'at': fields.Datetime.to_string(now)}
        days = self._attribution_days()
        request.future_response.set_cookie(
            VISITOR_KEY, self.link_code, max_age=days * 24 * 3600, expires=now + timedelta(days=days),
            httponly=True, samesite='Lax', cookie_type='optional')
        cart = request.cart
        if cart and cart.company_id == self.company_id and cart.video_commerce_source != 'code':
            cart.write({'video_commerce_id': self.id, 'video_commerce_source': 'link'})

    @api.model
    def _visitor_video(self, company):
        """The video the visitor of the current request came from, if any."""
        if not request:
            return self.browse()
        stored = request.session.get(VISITOR_KEY)
        if stored:
            code = stored['code']
            oldest = fields.Datetime.now() - timedelta(days=self._attribution_days())
            if fields.Datetime.to_datetime(stored['at']) < oldest:
                return self.browse()
        else:
            code = request.cookies.get(VISITOR_KEY)
        if not code:
            return self.browse()
        return self.sudo().search([('link_code', '=', code), ('company_id', '=', company.id)], limit=1)

    def _website_products(self, website):
        """Products of this video the current visitor can see in the shop, in the video's order."""
        self.ensure_one()
        products = self.sudo().product_line_ids.product_tmpl_id
        visible = self.env['product.template'].search(
            Domain.AND([website.sale_product_domain(), [('id', 'in', products.ids)]]))
        return self.env['product.template'].browse([p.id for p in products if p.id in visible._ids])
