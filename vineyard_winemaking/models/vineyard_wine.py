from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

ETHANOL_DENSITY = 0.789  # kg per litre: a standard drink is 10 g of alcohol


class VineyardWine(models.Model):
    """A wine as it is made and sold, e.g. "2027 Home Vineyard Shiraz"."""
    _name = 'vineyard.wine'
    _description = 'Wine'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'image.mixin']
    _order = 'vintage desc, name, id'

    name = fields.Char(required=True, tracking=True)
    active = fields.Boolean(default=True)
    vintage = fields.Date(tracking=True, index=True, help='Leave empty for a non-vintage wine.')
    style_id = fields.Many2one('vineyard.wine.style', string='Style', ondelete='restrict', tracking=True, index=True)
    recipe_id = fields.Many2one(
        'vineyard.recipe', string='Recipe', ondelete='restrict', tracking=True, check_company=True)
    responsible_person_id = fields.Many2one(
        'res.users', string='Responsible Person', default=lambda self: self.env.user, tracking=True, index=True,
        domain=[('share', '=', False)])
    company_id = fields.Many2one(
        'res.company', string='Company', required=True, index=True, default=lambda self: self.env.company,
        tracking=True)
    alcohol = fields.Float(string='Alcohol (%)', digits=(5, 1), tracking=True, aggregator='avg')
    bottle_size = fields.Float(string='Bottle Size (L)', digits=(6, 3), default=0.75, required=True)
    standard_drinks = fields.Float(
        string='Standard Drinks', digits=(5, 1), compute='_compute_standard_drinks', aggregator='avg',
        help='Per bottle, for the label (Australia: 10 g of alcohol each).')
    tasting_notes = fields.Html()

    bulk_product_id = fields.Many2one(
        'product.product', string='Wine in Bulk', readonly=True, copy=False, ondelete='restrict',
        help='The wine in tanks and barrels, in litres. Created when its first batch is made.')
    blend_product_id = fields.Many2one(
        'product.product', string='Blended Wine in Bulk', readonly=True, copy=False, ondelete='restrict',
        help='Used when batches of this same wine are blended together.')
    bottle_product_id = fields.Many2one(
        'product.product', string='Bottled Wine', copy=False, ondelete='restrict', check_company=True,
        domain=[('is_storable', '=', True), ('tracking', '=', 'lot')],
        help='What is sold. Left empty, it is created when the wine is first bottled, or with Create Product.')
    currency_id = fields.Many2one(related='company_id.currency_id')
    list_price = fields.Float(
        string='Price per Bottle', digits='Product Price', compute='_compute_list_price',
        inverse='_inverse_list_price', compute_sudo=True)
    packaging_ids = fields.One2many('vineyard.wine.packaging', 'wine_id', string='Packaging', copy=True)

    batch_ids = fields.One2many('vineyard.wine.batch', 'wine_id', string='Wine Batches')
    batch_count = fields.Integer(compute='_compute_batch_count')
    bottles_on_hand = fields.Float(
        string='Bottles on Hand', digits=(12, 0), compute='_compute_stock', compute_sudo=True)
    bulk_on_hand = fields.Float(string='In Cellar (L)', digits=(12, 1), compute='_compute_stock', compute_sudo=True)

    allocation_ids = fields.One2many(
        'vineyard.wine.allocation', 'wine_id', string='Allocations', copy=False,
        default=lambda self: [
            (0, 0, {'channel_id': channel.id}) for channel in self.env['vineyard.sales.channel'].search([])])
    allocated = fields.Integer(string='Bottles Allocated', compute='_compute_allocated')

    _bottle_product_uniq = models.Constraint(
        'UNIQUE(bottle_product_id)', 'Another wine is already sold as this product.')
    _bottle_size_positive = models.Constraint('CHECK(bottle_size > 0)', 'The bottle size must be more than zero.')

    @api.depends('name', 'vintage')
    def _compute_display_name(self):
        for wine in self:
            wine.display_name = f'{wine.vintage.year} {wine.name}' if wine.vintage and wine.name else wine.name

    @api.depends('alcohol', 'bottle_size')
    def _compute_standard_drinks(self):
        for wine in self:
            wine.standard_drinks = wine.bottle_size * wine.alcohol * ETHANOL_DENSITY

    @api.depends('bottle_product_id.list_price')
    def _compute_list_price(self):
        for wine in self:
            wine.list_price = wine.bottle_product_id.list_price

    def _inverse_list_price(self):
        for wine in self:
            product = wine.sudo().bottle_product_id
            if product:
                product.list_price = wine.list_price

    @api.depends('batch_ids')
    def _compute_batch_count(self):
        for wine in self:
            wine.batch_count = len(wine.batch_ids)

    @api.depends('bottle_product_id', 'bulk_product_id', 'blend_product_id')
    def _compute_stock(self):
        for wine in self:
            company = wine.with_company(wine.company_id)
            wine.bottles_on_hand = company.bottle_product_id.qty_available
            wine.bulk_on_hand = sum((company.bulk_product_id | company.blend_product_id).mapped('qty_available'))

    @api.depends('allocation_ids.bottles')
    def _compute_allocated(self):
        for wine in self:
            wine.allocated = sum(wine.allocation_ids.mapped('bottles'))

    @api.constrains('alcohol')
    def _check_alcohol(self):
        if any(not 0 <= wine.alcohol <= 100 for wine in self):
            raise ValidationError(self.env._('Alcohol must be between 0 and 100%.'))

    @api.model
    def _normalise_vintage(self, vals):
        if vals.get('vintage'):
            vals['vintage'] = fields.Date.to_date(vals['vintage']).replace(month=1, day=1)
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([self._normalise_vintage(dict(vals)) for vals in vals_list])

    def write(self, vals):
        return super().write(self._normalise_vintage(dict(vals)))

    # ── Products ─────────────────────────────────────────────────────────
    def _bulk_product_vals(self, name):
        self.ensure_one()
        return {
            'name': name, 'type': 'consu', 'is_storable': True, 'tracking': 'lot',
            'uom_id': self.env.ref('uom.product_uom_litre').id, 'sale_ok': False, 'purchase_ok': False,
            'company_id': self.company_id.id,
        }

    def _bottle_product_vals(self):
        self.ensure_one()
        return {
            'name': self.display_name, 'type': 'consu', 'is_storable': True, 'tracking': 'lot',
            'uom_id': self.env.ref('uom.product_uom_unit').id, 'sale_ok': True, 'purchase_ok': False,
            'company_id': self.company_id.id, 'image_1920': self.image_1920,
        }

    def _get_bulk_product(self, used_products):
        """The product a new batch of this wine is made as. Odoo doesn't let an
        order consume the product it makes, so blending batches of the same wine
        switches between two bulk products."""
        self.ensure_one()
        wine = self.sudo()
        if not wine.bulk_product_id:
            wine.bulk_product_id = self.env['product.product'].sudo().create(
                wine._bulk_product_vals(self.env._('%s (bulk)', wine.display_name)))
        if wine.bulk_product_id not in used_products:
            return wine.bulk_product_id
        if not wine.blend_product_id:
            wine.blend_product_id = self.env['product.product'].sudo().create(
                wine._bulk_product_vals(self.env._('%s (bulk blend)', wine.display_name)))
        if wine.blend_product_id not in used_products:
            return wine.blend_product_id
        raise UserError(self.env._(
            'These batches of "%s" have already been blended separately. Add the blended and unblended batches '
            'in two steps, or make the blend as a new wine.', wine.display_name))

    def _get_bottle_product(self):
        self.ensure_one()
        wine = self.sudo()
        if not wine.bottle_product_id:
            wine.bottle_product_id = self.env['product.product'].sudo().create(wine._bottle_product_vals())
        return wine.bottle_product_id

    def action_create_product(self):
        """Create the bottled product now, e.g. to set its price before bottling."""
        self.check_access('write')
        for wine in self:
            wine._get_bottle_product()

    # ── Sales ────────────────────────────────────────────────────────────
    def _bottles_sold(self):
        """Bottles sold, as {(wine id, channel code): bottles}. The sales add-ons
        (Sales, Point of Sale) add theirs."""
        return {}

    def action_open_batches(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Wine Batches'),
            'res_model': 'vineyard.wine.batch',
            'view_mode': 'list,form',
            'domain': [('wine_id', '=', self.id)],
            'context': {'default_wine_id': self.id},
        }


class VineyardWinePackaging(models.Model):
    """What goes on each bottle: glass, closure, labels, carton."""
    _name = 'vineyard.wine.packaging'
    _description = 'Wine Packaging'
    _order = 'wine_id, sequence, id'

    wine_id = fields.Many2one('vineyard.wine', string='Wine', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='wine_id.company_id', store=True)
    sequence = fields.Integer(default=10)
    product_id = fields.Many2one(
        'product.product', string='Product', required=True, ondelete='restrict', domain=[('type', '=', 'consu')])
    quantity = fields.Float(
        string='Per Bottle', required=True, default=1, digits=(12, 4), help='e.g. 0.0833 for a carton of twelve.')
    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')

    _quantity_positive = models.Constraint('CHECK(quantity > 0)', 'Packaging quantities must be more than zero.')


class VineyardWineAllocation(models.Model):
    """How many bottles of a wine are set aside for a sales channel, and how many it sold."""
    _name = 'vineyard.wine.allocation'
    _description = 'Wine Allocation'
    _order = 'wine_id, channel_id'
    _rec_name = 'channel_id'

    wine_id = fields.Many2one('vineyard.wine', string='Wine', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='wine_id.company_id', store=True)
    channel_id = fields.Many2one('vineyard.sales.channel', string='Channel', required=True, ondelete='restrict')
    bottles = fields.Integer(string='Allocated', help='Leave at 0 when the channel has no limit.')
    sold = fields.Float(compute='_compute_sold', digits=(12, 0), compute_sudo=True)
    remaining = fields.Float(compute='_compute_sold', digits=(12, 0), compute_sudo=True)

    _channel_uniq = models.Constraint('UNIQUE(wine_id, channel_id)', 'This wine already has an allocation for this channel.')
    _bottles_positive = models.Constraint('CHECK(bottles >= 0)', 'An allocation cannot be negative.')

    @api.depends('bottles', 'channel_id', 'wine_id')
    def _compute_sold(self):
        sold = self.wine_id._bottles_sold()
        for allocation in self:
            allocation.sold = sold.get((allocation.wine_id._origin.id, allocation.channel_id.code), 0)
            allocation.remaining = allocation.bottles - allocation.sold if allocation.bottles else 0
