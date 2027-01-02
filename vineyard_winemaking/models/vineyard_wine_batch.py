from collections import defaultdict

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

MAKE_GROUP = 'vineyard_winemaking.group_wine_batch_make'


class VineyardWineBatch(models.Model):
    """One lot of wine, from its grapes (or the wines blended into it) to the bottle."""
    _name = 'vineyard.wine.batch'
    _description = 'Wine Batch'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'
    _rec_names_search = ['name', 'wine_id.name']
    _check_company_auto = True

    name = fields.Char(string='Batch', readonly=True, copy=False, index=True, default='/')
    active = fields.Boolean(default=True)
    state = fields.Selection([
        ('draft', 'Planned'), ('making', 'Being Made'), ('cellar', 'In Cellar'), ('bottled', 'Bottled'),
        ('cancelled', 'Cancelled'),
    ], string='Status', default='draft', required=True, tracking=True, copy=False, index=True)
    stage_id = fields.Many2one(
        'vineyard.wine.stage', string='Stage', ondelete='restrict', tracking=True, index=True, copy=False,
        help='Where the wine is up to, e.g. fermenting or maturing.')
    wine_id = fields.Many2one(
        'vineyard.wine', string='Wine', required=True, ondelete='restrict', index=True, tracking=True)
    company_id = fields.Many2one(related='wine_id.company_id', store=True, index=True)
    recipe_id = fields.Many2one(
        'vineyard.recipe', string='Recipe', ondelete='restrict', tracking=True, index=True,
        compute='_compute_recipe_id', store=True, readonly=False, precompute=True)
    responsible_person_id = fields.Many2one(
        'res.users', string='Responsible Person', default=lambda self: self.env.user, tracking=True, index=True,
        domain=[('share', '=', False)])
    date_start = fields.Datetime(string='Started At', readonly=True, copy=False)
    planned_volume = fields.Float(string='Planned Volume (L)', digits=(12, 1), tracking=True)
    vessel_ids = fields.Many2many(
        'vineyard.vessel', 'vineyard_wine_batch_vessel_rel', 'batch_id', 'vessel_id', string='Vessels', copy=False,
        domain="[('company_id', '=', company_id)]")
    vessel_warning = fields.Char(compute='_compute_vessel_warning', compute_sudo=True)
    source_ids = fields.One2many('vineyard.wine.batch.source', 'batch_id', string='Made From', copy=True)
    reading_ids = fields.One2many('vineyard.wine.reading', 'batch_id', string='Readings')
    movement_ids = fields.One2many('vineyard.wine.movement', 'batch_id', string='Vessel History', copy=False)
    notes = fields.Html()

    lot_id = fields.Many2one('stock.lot', string='Lot', readonly=True, copy=False, index='btree_not_null')
    volume = fields.Float(
        string='In Cellar (L)', digits=(12, 1), compute='_compute_volume', compute_sudo=True)
    production_ids = fields.One2many(
        'mrp.production', 'wine_batch_id', string='Manufacturing Orders', copy=False)
    production_count = fields.Integer(compute='_compute_production_count', compute_sudo=True)

    # Where the wine came from, worked out through every blend back to the picks.
    variety_summary = fields.Char(string='Varieties', compute='_compute_origin', compute_sudo=True)
    vintage_summary = fields.Char(string='Vintages', compute='_compute_origin', compute_sudo=True)
    block_summary = fields.Char(string='Blocks', compute='_compute_origin', compute_sudo=True)

    @api.depends('wine_id')
    def _compute_recipe_id(self):
        for batch in self:
            batch.recipe_id = batch.wine_id.recipe_id or batch.recipe_id

    @api.depends('name', 'wine_id')
    def _compute_display_name(self):
        for batch in self:
            batch.display_name = f'{batch.name} {batch.wine_id.sudo().display_name or ""}'.strip()

    @api.depends('lot_id', 'state')
    def _compute_volume(self):
        for batch in self:
            batch.volume = batch.lot_id.product_qty

    @api.depends('production_ids')
    def _compute_production_count(self):
        for batch in self:
            batch.production_count = len(batch.production_ids)

    @api.depends('vessel_ids', 'planned_volume', 'state')
    def _compute_vessel_warning(self):
        for batch in self:
            messages = []
            if batch.state in ('draft', 'making', 'cellar') and batch.vessel_ids:
                volume = batch.volume if batch.state == 'cellar' else batch.planned_volume
                capacity = sum(batch.vessel_ids.mapped('capacity'))
                if capacity and volume > capacity:
                    messages.append(self.env._(
                        'The vessels hold %(capacity)g L, less than the %(volume)g L of wine.',
                        capacity=capacity, volume=volume))
                others = batch.vessel_ids.batch_ids.filtered(
                    lambda b: b.id != batch._origin.id and b.state in ('making', 'cellar'))
                if others:
                    messages.append(self.env._(
                        'These vessels also hold: %s.', ', '.join(others.mapped('display_name'))))
            batch.vessel_warning = ' '.join(messages)

    # ── Origin ───────────────────────────────────────────────────────────
    def _origin_shares(self):
        """The picks the batch is made of, as {pick: share of the wine's grapes} (shares add to 1)."""
        self.ensure_one()
        litres = defaultdict(float)
        per_kg = (self.company_id.vineyard_litres_per_tonne or 650) / 1000
        for source in self.source_ids:
            if source.kind == 'grapes' and source.pick_id:
                litres[source.pick_id] += source.quantity * per_kg
            elif source.kind == 'wine' and source.source_batch_id:
                for pick, share in source.source_batch_id._origin_shares().items():
                    litres[pick] += source.quantity * share
        total = sum(litres.values())
        return {pick: value / total for pick, value in litres.items()} if total else {}

    @api.depends('source_ids.quantity', 'source_ids.pick_id', 'source_ids.source_batch_id', 'source_ids.kind')
    def _compute_origin(self):
        def summary(shares, key):
            totals = defaultdict(float)
            for pick, share in shares.items():
                totals[key(pick) or self.env._('Unknown')] += share
            ordered = sorted(totals.items(), key=lambda item: -item[1])
            return ', '.join(f'{name} {share * 100:.0f}%' for name, share in ordered)

        for batch in self:
            shares = batch._origin_shares()
            batch.variety_summary = summary(shares, lambda p: p.variety_id.name)
            batch.vintage_summary = summary(shares, lambda p: p.vintage and str(p.vintage.year))
            batch.block_summary = summary(shares, lambda p: p.block_id.display_name)

    # ── CRUD ─────────────────────────────────────────────────────────────
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('vineyard.wine.batch') or '/'
        batches = super().create(vals_list)
        for batch in batches.filtered('vessel_ids'):
            batch._log_movement(self.env['vineyard.vessel'])
        return batches

    def write(self, vals):
        if 'vessel_ids' not in vals:
            return super().write(vals)
        before = {batch: batch.vessel_ids for batch in self}
        res = super().write(vals)
        for batch, vessels in before.items():
            if batch.vessel_ids != vessels:
                batch._log_movement(vessels)
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_except_made(self):
        if any(batch.state in ('making', 'cellar', 'bottled') for batch in self):
            raise UserError(self.env._('Wine that is being made or in the cellar cannot be deleted. Archive it instead.'))

    def _log_movement(self, from_vessels):
        """Keep the history of the vessels the wine has been in."""
        self.ensure_one()
        self.env['vineyard.wine.movement'].sudo().create({
            'batch_id': self.id,
            'from_vessels': ', '.join(from_vessels.mapped('name')),
            'to_vessels': ', '.join(self.vessel_ids.mapped('name')),
            'volume': self.volume or self.planned_volume,
            'user_id': self.env.uid,
        })

    # ── Recipe ───────────────────────────────────────────────────────────
    def action_load_recipe(self):
        """Fill in Made From with the recipe's ingredients, scaled to the planned volume."""
        self.ensure_one()
        recipe = self.recipe_id
        if self.state != 'draft' or not recipe:
            return
        if not recipe.volume:
            raise UserError(self.env._('"%s" has no liquids yet, so it cannot be scaled.', recipe.display_name))
        if not self.planned_volume:
            self.planned_volume = recipe.volume
        factor = self.planned_volume / recipe.volume
        self.source_ids = [(5, 0, 0)] + [(0, 0, {
            'sequence': line.sequence,
            'kind': 'wine' if line.kind == 'wine' else 'ingredient',
            'name': line.name,
            'product_id': line.product_id.id if line.kind != 'wine' else False,
            'quantity': (line.litres if line.kind == 'wine' else line.quantity) * factor,
            'uom_id': line.uom_id.id if line.kind != 'wine' else self.env.ref('uom.product_uom_litre').id,
        }) for line in recipe.line_ids]

    # ── Making ───────────────────────────────────────────────────────────
    def _check_make_permission(self):
        if not self.env.user.has_group(MAKE_GROUP):
            raise AccessError(self.env._(
                'Only users with the "Wine Batches: Make and Bottle" permission can make, bottle or cancel wine.'))
        # The actions write with sudo(): the user must be able to see the batch.
        self.check_access('read')

    def _create_production(self, product, quantity, components, workorders=()):
        """A confirmed manufacturing order that takes exactly the given lots.
        ``components``: list of (product, quantity in its unit, lot or None)."""
        self.ensure_one()
        env = self.env(su=True)
        # Two picks of one variety are one component with two lots.
        needed = {}
        for component, qty, lot in components:
            needed.setdefault(component, []).append((qty, lot))
        production = env['mrp.production'].with_company(self.company_id).create({
            'product_id': product.id,
            'product_qty': quantity,
            'product_uom_id': product.uom_id.id,
            'bom_id': False,
            'company_id': self.company_id.id,
            'origin': self.name,
            'user_id': self.env.uid,
            'wine_batch_id': self.id,
            'workorder_ids': [(0, 0, vals) for vals in workorders],
        })
        production.move_raw_ids = [(0, 0, dict(
            production._get_move_raw_values(component, sum(qty for qty, _lot in parts), component.uom_id),
            manual_consumption=True,
        )) for component, parts in needed.items()]
        production.action_confirm()
        for move in production.move_raw_ids:
            parts = needed.get(move.product_id, [])
            if not any(lot for _qty, lot in parts):
                continue
            # Take the chosen lots, not whichever Odoo would reserve.
            move._do_unreserve()
            for qty, lot in parts:
                self._reserve_lot(move, lot, qty)
        return production

    def _reserve_lot(self, move, lot, quantity):
        uom = move.product_id.uom_id
        quants = self.env['stock.quant'].sudo().search([
            ('lot_id', '=', lot.id), ('location_id.usage', '=', 'internal'), ('company_id', '=', self.company_id.id)])
        free = sum(quant.quantity - quant.reserved_quantity for quant in quants)
        if uom.compare(free, quantity) < 0:
            raise UserError(self.env._(
                'Only %(free)g %(unit)s of %(lot)s is free, less than the %(needed)g %(unit)s needed.',
                free=max(free, 0), unit=uom.name, lot=lot.display_name, needed=quantity))
        for quant in quants:
            take = min(quant.quantity - quant.reserved_quantity, quantity)
            if uom.compare(take, 0) <= 0:
                continue
            self.env['stock.move.line'].sudo().create({
                'move_id': move.id,
                'product_id': move.product_id.id,
                'product_uom_id': uom.id,
                'quantity': take,
                'lot_id': lot.id,
                'location_id': quant.location_id.id,
                'location_dest_id': move.location_dest_id.id,
                'company_id': move.company_id.id,
            })
            quantity = uom.round(quantity - take)

    def _finish_production(self, production, quantity, lot):
        """Mark an order as done with what was really made, using all its components."""
        production = production.sudo()
        if not production.lot_producing_ids:
            production.lot_producing_ids = lot
        production.qty_producing = quantity
        for move in production.move_raw_ids.filtered(lambda m: m.state not in ('done', 'cancel')):
            if move.product_uom.compare(move.quantity, move.product_uom_qty) != 0:
                move.quantity = move.product_uom_qty
            move.picked = True
        production.with_context(
            skip_backorder=True, skip_consumption=True, skip_redirection=True, mo_ids_to_backorder=[],
        ).button_mark_done()
        if production.state != 'done':
            raise UserError(self.env._(
                '%s could not be finished. Check it in Manufacturing, e.g. for ingredients that need a lot number.',
                production.name))

    def action_make(self):
        """Create the manufacturing order that turns the grapes, wines and ingredients into this wine."""
        self._check_make_permission()
        for batch in self.sudo():
            if batch.state != 'draft':
                raise UserError(self.env._('%s has already been started.', batch.name))
            if batch.planned_volume <= 0:
                raise UserError(self.env._('Enter the Planned Volume of %s first.', batch.name))
            if not batch.source_ids:
                raise UserError(self.env._(
                    'Add what %s is made from first: picks of grapes, other batches, or a recipe.', batch.name))
            components = [source._component() for source in batch.source_ids]
            used = self.env['product.product'].sudo().union(*(component[0] for component in components))
            product = batch.wine_id._get_bulk_product(used)
            lot = self.env['stock.lot'].sudo().create({
                'name': batch.name, 'product_id': product.id, 'company_id': batch.company_id.id,
                'wine_batch_id': batch.id})
            steps = batch.recipe_id.step_ids.filtered('workcenter_id')
            production = batch.with_user(self.env.user)._create_production(
                product, batch.planned_volume, components,
                [{'name': step.name, 'workcenter_id': step.workcenter_id.id,
                  'product_uom_id': product.uom_id.id, 'duration_expected': step.minutes or 60} for step in steps])
            production.sudo().lot_producing_ids = lot
            batch.write({
                'state': 'making', 'lot_id': lot.id, 'date_start': fields.Datetime.now(),
                'stage_id': batch.stage_id.id or self.env['vineyard.wine.stage'].search([], limit=1).id})

    def _making_production(self):
        self.ensure_one()
        return self.sudo().production_ids.filtered(
            lambda p: p.wine_production_type == 'make' and p.state not in ('done', 'cancel'))[:1]

    def action_finish(self):
        """Ask for the volume really made."""
        self._check_make_permission()
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Move to Cellar'),
            'res_model': 'vineyard.batch.finish',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_batch_id': self.id, 'default_volume': self.planned_volume},
        }

    def _finish(self, volume):
        self._check_make_permission()
        self.ensure_one()
        production = self._making_production()
        if not production:
            raise UserError(self.env._('%s has no manufacturing order to finish.', self.name))
        self._finish_production(production, volume, self.sudo().lot_id)

    def action_bottle(self):
        self._check_make_permission()
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Bottle Wine'),
            'res_model': 'vineyard.bottling',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_batch_id': self.id},
        }

    def _bottle(self, bottles, litres, finish=True):
        """Bottle some of the batch. The bottles' lot carries the batch's name."""
        self._check_make_permission()
        self.ensure_one()
        batch = self.sudo()
        wine = batch.wine_id
        product = wine._get_bottle_product()
        components = [(batch.lot_id.product_id, litres, batch.lot_id)]
        for packaging in wine.packaging_ids:
            components.append((packaging.product_id, packaging.quantity * bottles, None))
        production = self._create_production(product, bottles, components)
        lot = self.env['stock.lot'].sudo().search([
            ('wine_batch_id', '=', batch.id), ('product_id', '=', product.id)], limit=1)
        lot = lot or self.env['stock.lot'].sudo().create({
            'name': f'L{batch.name}', 'product_id': product.id, 'company_id': batch.company_id.id,
            'wine_batch_id': batch.id})
        production.sudo().write({'wine_production_type': 'bottle', 'lot_producing_ids': [(6, 0, lot.ids)]})
        if finish:
            self._finish_production(production, bottles, lot)
        return production

    def _production_done(self, production):
        """Called when one of the batch's manufacturing orders is done, here or in Manufacturing."""
        self.ensure_one()
        if production.wine_production_type == 'make' and self.state == 'making':
            self.state = 'cellar'
        elif production.wine_production_type == 'bottle':
            self.invalidate_recordset(['volume'])
            if self.lot_id.product_id.uom_id.compare(self.lot_id.product_qty, 0) <= 0:
                self.write({'state': 'bottled', 'vessel_ids': [(5, 0, 0)]})

    def action_cancel(self):
        self._check_make_permission()
        for batch in self.sudo():
            if batch.state not in ('draft', 'making'):
                raise UserError(self.env._('%s is already wine in the cellar, so it cannot be cancelled.', batch.name))
            batch.production_ids.filtered(lambda p: p.state != 'done').action_cancel()
            batch.write({'state': 'cancelled', 'vessel_ids': [(5, 0, 0)]})

    def action_reset(self):
        self._check_make_permission()
        for batch in self.sudo().filtered(lambda b: b.state == 'cancelled'):
            # Its next order gets a new lot, as the wine may be made from something else.
            lot, batch.lot_id = batch.lot_id, False
            lot.name = f'{lot.name}-X{lot.id}' if lot else False
            batch.state = 'draft'

    def action_open_productions(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Manufacturing Orders'),
            'res_model': 'mrp.production',
            'view_mode': 'list,form',
            'domain': [('wine_batch_id', '=', self.id)],
            'context': {'create': False},
        }

    def action_open_readings(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Readings'),
            'res_model': 'vineyard.wine.reading',
            'view_mode': 'graph,list,form',
            'domain': [('batch_id', '=', self.id)],
            'context': {'default_batch_id': self.id},
        }


class VineyardWineBatchSource(models.Model):
    """Something that goes into a batch: a pick of grapes, another batch, or an ingredient."""
    _name = 'vineyard.wine.batch.source'
    _description = 'Wine Batch Source'
    _order = 'batch_id, sequence, id'

    batch_id = fields.Many2one('vineyard.wine.batch', string='Batch', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='batch_id.company_id', store=True)
    batch_state = fields.Selection(related='batch_id.state', string='Batch Status')
    sequence = fields.Integer(default=10)
    # Technical: which of the fields below is used depends on it.
    kind = fields.Selection([
        ('grapes', 'Grapes'), ('wine', 'Wine'), ('ingredient', 'Ingredient'),
    ], string='Type', required=True, default='grapes')
    name = fields.Char(string='Description', help='From the recipe: what is needed here.')
    pick_id = fields.Many2one(
        'vineyard.harvest.pick', string='Pick', ondelete='restrict', index=True,
        domain="[('in_stock', '=', True), ('company_id', '=', company_id)]")
    source_batch_id = fields.Many2one(
        'vineyard.wine.batch', string='Wine Batch', ondelete='restrict', index=True,
        domain="[('state', '=', 'cellar'), ('company_id', '=', company_id), ('id', '!=', batch_id)]")
    product_id = fields.Many2one(
        'product.product', string='Product', ondelete='restrict', domain=[('type', '=', 'consu')])
    lot_id = fields.Many2one(
        'stock.lot', string='Product Lot', domain="[('product_id', '=', product_id)]",
        help='Which lot of the ingredient is used, when it is tracked by lot.')
    product_tracking = fields.Selection(related='product_id.tracking', string='Tracking')
    quantity = fields.Float(
        required=True, digits=(12, 3), compute='_compute_quantity', store=True, readonly=False, precompute=True)
    uom_id = fields.Many2one(
        'uom.uom', string='Unit', compute='_compute_uom_id', store=True, readonly=False, precompute=True)

    _quantity_positive = models.Constraint('CHECK(quantity > 0)', 'Everything that goes into a batch needs a quantity.')

    @api.depends('kind', 'pick_id')
    def _compute_quantity(self):
        for source in self:
            if source.kind == 'grapes' and source.pick_id:
                source.quantity = source.pick_id.stock_quantity
            else:
                source.quantity = source.quantity or 1

    @api.depends('kind', 'product_id')
    def _compute_uom_id(self):
        for source in self:
            if source.kind == 'grapes':
                source.uom_id = self.env.ref('uom.product_uom_kgm')
            elif source.kind == 'wine':
                source.uom_id = self.env.ref('uom.product_uom_litre')
            else:
                source.uom_id = source.product_id.uom_id or source.uom_id or self.env.ref('uom.product_uom_gram')

    @api.depends('pick_id', 'source_batch_id', 'product_id', 'name')
    def _compute_display_name(self):
        for source in self:
            record = source.sudo()
            source.display_name = (
                record.pick_id or record.source_batch_id or record.product_id).display_name or source.name

    @api.constrains('source_batch_id', 'batch_id')
    def _check_source_batch(self):
        for source in self:
            if source.source_batch_id == source.batch_id:
                raise ValidationError(self.env._('A batch cannot be made from itself.'))

    @api.model_create_multi
    def create(self, vals_list):
        sources = super().create(vals_list)
        sources._check_batch_planned()
        return sources

    def write(self, vals):
        self._check_batch_planned()
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_started(self):
        self._check_batch_planned()

    def _check_batch_planned(self):
        """What a wine was made from is its record of origin: fixed once it is started."""
        for batch in self.batch_id.sudo():
            if batch.state != 'draft':
                raise UserError(self.env._('%s has been started, so what it is made from cannot change.', batch.name))

    def _component(self):
        """(product, quantity in the product's unit, lot) for the manufacturing order."""
        self.ensure_one()
        if self.kind == 'grapes':
            if not self.pick_id.in_stock:
                raise UserError(self.env._('Choose a pick of grapes that is in stock for "%s".', self.name or self.batch_id.name))
            product, lot = self.pick_id.lot_id.product_id, self.pick_id.lot_id
        elif self.kind == 'wine':
            if self.source_batch_id.state != 'cellar':
                raise UserError(self.env._(
                    'Choose which wine batch in the cellar to use for "%s".', self.name or self.batch_id.name))
            product, lot = self.source_batch_id.lot_id.product_id, self.source_batch_id.lot_id
        else:
            product, lot = self.product_id, self.lot_id
            if not product:
                raise UserError(self.env._('Choose the product to use for "%s".', self.name or self.batch_id.name))
            if product.tracking != 'none' and not lot:
                raise UserError(self.env._('Choose which lot of "%s" to use.', product.display_name))
        uom = self.uom_id or product.uom_id
        if not uom._has_common_reference(product.uom_id):
            raise UserError(self.env._(
                '"%(product)s" is kept in stock in %(stock_unit)s, so it cannot be used in %(unit)s.',
                product=product.display_name, stock_unit=product.uom_id.name, unit=uom.name))
        return product, uom._compute_quantity(self.quantity, product.uom_id), lot


class VineyardWineReading(models.Model):
    """Measurements of a batch as it ferments and matures."""
    _name = 'vineyard.wine.reading'
    _description = 'Wine Reading'
    _order = 'date desc, id desc'
    _rec_name = 'date'

    batch_id = fields.Many2one('vineyard.wine.batch', string='Batch', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='batch_id.company_id', store=True)
    date = fields.Datetime(string='Measured At', required=True, default=fields.Datetime.now)
    user_id = fields.Many2one('res.users', string='Measured By', default=lambda self: self.env.user)
    baume = fields.Float(string='Sugar (°Baumé)', digits=(5, 1), aggregator='avg')
    temperature = fields.Float(string='Temperature (°C)', digits=(4, 1), aggregator='avg')
    ph = fields.Float(string='pH', digits=(4, 2), aggregator='avg')
    titratable_acidity = fields.Float(string='Titratable Acidity (g/L)', digits=(5, 1), aggregator='avg')
    volatile_acidity = fields.Float(string='Volatile Acidity (g/L)', digits=(5, 2), aggregator='avg')
    free_so2 = fields.Float(string='Free SO₂ (mg/L)', digits=(5, 0), aggregator='avg')
    total_so2 = fields.Float(string='Total SO₂ (mg/L)', digits=(5, 0), aggregator='avg')
    residual_sugar = fields.Float(string='Residual Sugar (g/L)', digits=(6, 1), aggregator='avg')
    alcohol = fields.Float(string='Alcohol (%)', digits=(5, 1), aggregator='avg')
    notes = fields.Text(string='Tasting Notes')


class VineyardWineMovement(models.Model):
    """History of the vessels a batch has been in (logged automatically)."""
    _name = 'vineyard.wine.movement'
    _description = 'Wine Vessel Movement'
    _order = 'date desc, id desc'
    _rec_name = 'date'

    batch_id = fields.Many2one('vineyard.wine.batch', string='Batch', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='batch_id.company_id', store=True)
    date = fields.Datetime(string='Moved At', required=True, default=fields.Datetime.now, readonly=True)
    user_id = fields.Many2one('res.users', string='Moved By', readonly=True)
    from_vessels = fields.Char(string='From', readonly=True)
    to_vessels = fields.Char(string='To', readonly=True)
    volume = fields.Float(string='Volume (L)', digits=(12, 1), readonly=True)
