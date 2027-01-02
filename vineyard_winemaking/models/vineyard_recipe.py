from odoo import api, fields, models
from odoo.exceptions import ValidationError

# Technical: how a line is measured and what a batch does with it depend on it.
LINE_KINDS = [
    ('wine', 'Base Wine'),
    ('spirit', 'Spirit'),
    ('ingredient', 'Ingredient'),
]


class VineyardRecipe(models.Model):
    """The recipe book: how to make a blended, infused or fortified wine."""
    _name = 'vineyard.recipe'
    _description = 'Wine Recipe'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'image.mixin']
    _order = 'name, version desc, id desc'

    name = fields.Char(required=True, tracking=True)
    active = fields.Boolean(default=True)
    version = fields.Integer(default=1, readonly=True, copy=False)
    previous_id = fields.Many2one('vineyard.recipe', string='Previous Version', readonly=True, copy=False)
    style_id = fields.Many2one('vineyard.wine.style', string='Style', ondelete='restrict', tracking=True, index=True)
    responsible_person_id = fields.Many2one(
        'res.users', string='Responsible Person', default=lambda self: self.env.user, tracking=True, index=True,
        domain=[('share', '=', False)])
    company_id = fields.Many2one(
        'res.company', string='Company', required=True, index=True, default=lambda self: self.env.company,
        tracking=True)
    description = fields.Html(help='What the wine is meant to be like.')
    line_ids = fields.One2many('vineyard.recipe.line', 'recipe_id', string='Ingredients', copy=True)
    step_ids = fields.One2many('vineyard.recipe.step', 'recipe_id', string='Method', copy=True)
    volume = fields.Float(
        string='Makes (L)', digits=(12, 2), compute='_compute_volume', store=True,
        help='The liquids of the recipe added together. A batch scales every ingredient to its own volume.')
    alcohol = fields.Float(
        string='Estimated Alcohol (%)', digits=(5, 1), compute='_compute_volume', store=True, aggregator='avg',
        help='Worked out from the alcohol of each liquid and how much of it goes in.')
    total_days = fields.Integer(string='Time (Days)', compute='_compute_total_days', store=True)
    target_alcohol = fields.Float(string='Target Alcohol (%)', digits=(5, 1), tracking=True, aggregator='avg')
    target_sugar = fields.Float(string='Target Residual Sugar (g/L)', digits=(6, 1), tracking=True, aggregator='avg')
    target_ph = fields.Float(string='Target pH', digits=(4, 2), tracking=True, aggregator='avg')
    batch_ids = fields.One2many('vineyard.wine.batch', 'recipe_id', string='Wine Batches')
    batch_count = fields.Integer(compute='_compute_batch_count')

    @api.depends('line_ids.litres', 'line_ids.alcohol')
    def _compute_volume(self):
        for recipe in self:
            volume = sum(recipe.line_ids.mapped('litres'))
            recipe.volume = volume
            recipe.alcohol = sum(line.litres * line.alcohol for line in recipe.line_ids) / volume if volume else 0

    @api.depends('step_ids.days')
    def _compute_total_days(self):
        for recipe in self:
            recipe.total_days = sum(recipe.step_ids.mapped('days'))

    @api.depends('batch_ids')
    def _compute_batch_count(self):
        for recipe in self:
            recipe.batch_count = len(recipe.batch_ids)

    @api.depends('name', 'version')
    def _compute_display_name(self):
        for recipe in self:
            recipe.display_name = f'{recipe.name} (v{recipe.version})' if recipe.version > 1 else recipe.name

    def action_new_version(self):
        """Copy the recipe to change it, keeping this version as it was for the batches made from it."""
        self.ensure_one()
        new = self.copy({'name': self.name})
        new.write({'version': self.version + 1, 'previous_id': self.id})
        self.active = False
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'vineyard.recipe',
            'res_id': new.id,
            'view_mode': 'form',
        }

    def copy_data(self, default=None):
        default = dict(default or {})
        return [
            dict(vals, name=default.get('name') or self.env._('%s (copy)', recipe.name))
            for recipe, vals in zip(self, super().copy_data(default))]

    def action_make(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Wine Batch'),
            'res_model': 'vineyard.wine.batch',
            'view_mode': 'form',
            'context': {'default_recipe_id': self.id, 'default_planned_volume': self.volume},
        }

    def action_open_batches(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Wine Batches'),
            'res_model': 'vineyard.wine.batch',
            'view_mode': 'list,form',
            'domain': [('recipe_id', '=', self.id)],
            'context': {'default_recipe_id': self.id},
        }


class VineyardRecipeLine(models.Model):
    _name = 'vineyard.recipe.line'
    _description = 'Recipe Ingredient'
    _order = 'recipe_id, sequence, id'

    recipe_id = fields.Many2one('vineyard.recipe', string='Recipe', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='recipe_id.company_id', store=True)
    sequence = fields.Integer(default=10)
    kind = fields.Selection(LINE_KINDS, string='Type', required=True, default='wine')
    variety_id = fields.Many2one(
        'vineyard.variety', string='Variety', ondelete='restrict', help='The variety of the base wine.')
    product_id = fields.Many2one(
        'product.product', string='Product', ondelete='restrict', domain=[('type', '=', 'consu')],
        help='What is taken from stock. Can be filled in later, when the recipe is made.')
    name = fields.Char(
        string='Description', required=True, compute='_compute_name', store=True, readonly=False, precompute=True)
    quantity = fields.Float(required=True, digits=(12, 3), default=1)
    uom_id = fields.Many2one(
        'uom.uom', string='Unit', required=True, compute='_compute_uom_id', store=True, readonly=False,
        precompute=True)
    litres = fields.Float(
        string='Volume (L)', digits=(12, 3), compute='_compute_litres', store=True,
        help='What the line adds to the volume of the wine. Dry ingredients add nothing.')
    percentage = fields.Float(string='% of Volume', digits=(5, 1), compute='_compute_percentage')
    alcohol = fields.Float(string='Alcohol (%)', digits=(5, 1), aggregator='avg')
    steep_days = fields.Integer(string='Infuse For (Days)', help='How long it stays in the wine before it is taken out.')
    notes = fields.Char(help='e.g. "Lightly toasted, in a muslin bag".')

    _quantity_positive = models.Constraint('CHECK(quantity > 0)', 'Recipe quantities must be more than zero.')

    @api.depends('variety_id', 'product_id')
    def _compute_name(self):
        for line in self:
            line.name = line.product_id.name or line.variety_id.name or line.name

    @api.depends('kind', 'product_id')
    def _compute_uom_id(self):
        litre = self.env.ref('uom.product_uom_litre')
        gram = self.env.ref('uom.product_uom_gram')
        for line in self:
            if line.kind == 'ingredient':
                line.uom_id = line.product_id.uom_id or line.uom_id or gram
            else:
                line.uom_id = litre

    @api.depends('quantity', 'uom_id')
    def _compute_litres(self):
        litre = self.env.ref('uom.product_uom_litre')
        for line in self:
            is_liquid = line.uom_id and line.uom_id._has_common_reference(litre)
            line.litres = line.uom_id._compute_quantity(line.quantity, litre, round=False) if is_liquid else 0

    @api.depends('litres', 'recipe_id.volume')
    def _compute_percentage(self):
        for line in self:
            volume = line.recipe_id.volume
            line.percentage = line.litres / volume * 100 if volume else 0

    @api.constrains('alcohol')
    def _check_alcohol(self):
        if any(not 0 <= line.alcohol <= 100 for line in self):
            raise ValidationError(self.env._('Alcohol must be between 0 and 100%.'))

    @api.constrains('kind', 'uom_id')
    def _check_liquid_unit(self):
        litre = self.env.ref('uom.product_uom_litre')
        for line in self:
            if line.kind != 'ingredient' and not line.uom_id._has_common_reference(litre):
                raise ValidationError(self.env._('Wines and spirits are measured by volume, e.g. in litres.'))


class VineyardRecipeStep(models.Model):
    _name = 'vineyard.recipe.step'
    _description = 'Recipe Step'
    _order = 'recipe_id, sequence, id'

    recipe_id = fields.Many2one('vineyard.recipe', string='Recipe', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='recipe_id.company_id', store=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string='Step', required=True)
    instructions = fields.Text()
    days = fields.Integer(help='How long the step takes, e.g. 14 days of infusing.')
    temperature = fields.Float(string='Temperature (°C)', digits=(4, 1), aggregator='avg')
    workcenter_id = fields.Many2one(
        'mrp.workcenter', string='Work Centre', ondelete='set null',
        help='Steps with a work centre become work orders in Manufacturing, and show in its Work Centre app.')
    minutes = fields.Float(string='Work Time (Minutes)', digits=(8, 0), help='Expected hands-on time.')
