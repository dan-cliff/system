from odoo import api, fields, models
from odoo.exceptions import UserError


class VineyardHarvest(models.Model):
    _inherit = 'vineyard.harvest'

    to_receive = fields.Boolean(compute='_compute_to_receive')
    received_count = fields.Integer(string='Grape Lots', compute='_compute_to_receive')

    @api.depends('state', 'pick_ids.stock_move_id', 'pick_ids.grade_id.receive_in_stock')
    def _compute_to_receive(self):
        for harvest in self:
            harvest.received_count = len(harvest.pick_ids.filtered('stock_move_id'))
            harvest.to_receive = harvest.state == 'done' and bool(harvest.pick_ids._to_receive())

    def action_complete(self):
        res = super().action_complete()
        self.sudo().filtered(
            lambda h: h.state == 'done' and h.company_id.vineyard_receive_on_complete).pick_ids._receive()
        return res

    def action_receive(self):
        self._check_complete_permission()
        self.sudo().filtered(lambda h: h.state == 'done').pick_ids._receive()

    def action_cancel(self):
        res = super().action_cancel()
        self.sudo().pick_ids._return()
        return res

    def action_reopen(self):
        res = super().action_reopen()
        self.sudo().pick_ids._return()
        return res

    def action_open_lots(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Grape Lots'),
            'res_model': 'stock.lot',
            'view_mode': 'list,form',
            'domain': [('harvest_pick_id', 'in', self.pick_ids.ids)],
            'context': {'create': False},
        }


class VineyardHarvestPick(models.Model):
    _inherit = 'vineyard.harvest.pick'

    lot_id = fields.Many2one('stock.lot', string='Lot', readonly=True, copy=False, index='btree_not_null')
    stock_move_id = fields.Many2one('stock.move', string='Stock Move', readonly=True, copy=False)
    in_stock = fields.Boolean(string='Received', compute='_compute_in_stock', store=True)
    stock_quantity = fields.Float(
        string='In Stock (kg)', digits=(12, 1), compute='_compute_stock_quantity', compute_sudo=True)

    @api.depends('stock_move_id')
    def _compute_in_stock(self):
        for pick in self:
            pick.in_stock = bool(pick.stock_move_id)

    @api.depends('lot_id', 'stock_move_id')
    def _compute_stock_quantity(self):
        for pick in self:
            pick.stock_quantity = pick.lot_id.product_qty

    def _to_receive(self):
        return self.filtered(
            lambda p: not p.stock_move_id and p.net_weight > 0 and (not p.grade_id or p.grade_id.receive_in_stock))

    def _stock_transfer(self, source, destination, lot, date):
        """Move the pick's grapes between two locations, done straight away."""
        self.ensure_one()
        product = lot.product_id
        move = self.env['stock.move'].with_company(self.company_id).create({
            'product_id': product.id,
            'product_uom': product.uom_id.id,
            'product_uom_qty': self.net_weight,
            'location_id': source.id,
            'location_dest_id': destination.id,
            'company_id': self.company_id.id,
            'origin': self.harvest_id.name,
            'date': date,
            'move_line_ids': [(0, 0, {
                'product_id': product.id,
                'product_uom_id': product.uom_id.id,
                'quantity': self.net_weight,
                'lot_id': lot.id,
                'location_id': source.id,
                'location_dest_id': destination.id,
                'company_id': self.company_id.id,
            })],
        })
        move._action_confirm()
        move.picked = True
        move._action_done()
        return move

    def _receive(self):
        """Receive the picks into stock, each as its own lot."""
        for pick in self._to_receive():
            company = pick.company_id
            if not pick.variety_id:
                raise UserError(self.env._(
                    'Choose the grape variety of %s so its grapes can go into stock.', pick.harvest_id.name))
            destination = company._vineyard_grape_location()
            if not destination:
                raise UserError(self.env._(
                    '%s has no warehouse to receive grapes into. Add one in Inventory, or choose a location '
                    'in Settings › Vineyard.', company.name))
            product = pick.variety_id._get_grape_product().with_company(company)
            if pick.lot_id.product_id != product:
                pick.lot_id = self.env['stock.lot'].create({
                    'name': pick.name, 'product_id': product.id, 'company_id': company.id,
                    'harvest_pick_id': pick.id})
            pick.stock_move_id = pick._stock_transfer(
                product.property_stock_production, destination, pick.lot_id, pick.date)

    def _return(self):
        """Take received picks back out of stock, so the harvest can be corrected."""
        for pick in self.filtered('stock_move_id'):
            move = pick.stock_move_id
            quants = self.env['stock.quant'].search([
                ('lot_id', '=', pick.lot_id.id), ('location_id', '=', move.location_dest_id.id)])
            free = sum(quants.mapped('quantity')) - sum(quants.mapped('reserved_quantity'))
            if pick.lot_id.product_id.uom_id.compare(free, pick.net_weight) < 0:
                raise UserError(self.env._(
                    'The grapes of pick %s have been used, reserved or moved, so its harvest can no longer be '
                    'reopened or cancelled.', pick.name))
            pick._stock_transfer(move.location_dest_id, move.location_id, pick.lot_id, fields.Datetime.now())
            pick.stock_move_id = False
