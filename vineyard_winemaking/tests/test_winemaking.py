from datetime import date

from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestWinemaking(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.litre = cls.env.ref('uom.product_uom_litre')
        cls.gram = cls.env.ref('uom.product_uom_gram')
        cls.shiraz = cls.env.ref('vineyard_management.variety_shiraz')
        cls.viognier = cls.env.ref('vineyard_management.variety_viognier')
        site = cls.env['vineyard.vineyard'].create({'name': 'Home', 'code': 'HV'})
        cls.blocks = cls.env['vineyard.block'].create([
            {'name': 'North', 'code': 'B1', 'vineyard_id': site.id, 'area': 1, 'variety_id': cls.shiraz.id},
            {'name': 'South', 'code': 'B2', 'vineyard_id': site.id, 'area': 1, 'variety_id': cls.viognier.id}])
        harvests = cls.env['vineyard.harvest'].create([{
            'block_id': block.id, 'date_planned': date(2027, 3, 1),
            'pick_ids': [(0, 0, {'gross_weight': 1000}), (0, 0, {'gross_weight': 1000})],
        } for block in cls.blocks])
        harvests.action_complete()
        cls.shiraz_picks, cls.viognier_picks = harvests[0].pick_ids, harvests[1].pick_ids
        cls.wine = cls.env['vineyard.wine'].create({
            'name': 'Home Shiraz', 'vintage': '2027-04-02', 'alcohol': 14})
        # A cellar hand with no Inventory or Manufacturing permissions.
        cls.maker = new_test_user(cls.env, login='winemaker', groups=','.join(['base.group_user'] + [
            f'vineyard_winemaking.group_{name}' for name in (
                'wine_edit_all', 'recipe_edit_all', 'wine_batch_edit_all', 'wine_batch_make')] + [
            'vineyard_management.group_harvest_view_all']))

    def _batch(self, wine, sources, volume, make=True, finish=True, user=None):
        batch = self.env['vineyard.wine.batch'].with_user(user or self.maker).create({
            'wine_id': wine.id, 'planned_volume': volume, 'source_ids': [(0, 0, vals) for vals in sources]})
        if make:
            batch.action_make()
            if finish:
                batch._finish(volume)
        return batch

    def _grapes(self, picks, quantity=1000):
        return [{'kind': 'grapes', 'pick_id': pick.id, 'quantity': quantity} for pick in picks]

    def test_grapes_to_bottles(self):
        """The whole process: two picks, one batch, bottled in two runs, traced back."""
        batch = self._batch(self.wine, self._grapes(self.shiraz_picks), 1300, finish=False)
        self.assertEqual(batch.state, 'making')
        production = batch.sudo().production_ids
        self.assertEqual(production.state, 'confirmed')
        self.assertEqual(
            {line.lot_id: line.quantity for line in production.move_raw_ids.move_line_ids},
            {pick.lot_id: 1000 for pick in self.shiraz_picks})
        # Less wine than planned: all the grapes are used all the same.
        wizard = self.env['vineyard.batch.finish'].with_user(self.maker).create({'batch_id': batch.id, 'volume': 1250})
        wizard.action_confirm()
        self.assertEqual(batch.state, 'cellar')
        self.assertEqual(batch.volume, 1250)
        self.assertEqual(production.state, 'done')
        self.assertFalse(any(self.shiraz_picks.mapped('stock_quantity')))
        self.assertEqual(batch.variety_summary, 'Shiraz 100%')
        self.assertEqual(batch.vintage_summary, '2027 100%')
        self.assertEqual(self.env['mrp.production'].search_count([('wine_batch_id', '=', batch.id)]), 1)

        glass = self.env['product.product'].create({'name': 'Bottle', 'is_storable': True})
        self.env['stock.quant']._update_available_quantity(
            glass, self.env.company._vineyard_grape_location(), 5000)
        self.wine.packaging_ids = [(0, 0, {'product_id': glass.id, 'quantity': 1})]
        bottling = self.env['vineyard.bottling'].with_user(self.maker).create({'batch_id': batch.id})
        self.assertEqual(bottling.bottles, 1666)
        bottling.bottles = 1000
        self.assertEqual(bottling.litres, 750)
        bottling.action_confirm()
        self.assertEqual(self.wine.bottles_on_hand, 1000)
        self.assertEqual(batch.volume, 500)
        self.assertEqual(batch.state, 'cellar')
        self.assertEqual(glass.qty_available, 4000)
        # The rest: 10 L are lost on the line.
        self.env['vineyard.bottling'].with_user(self.maker).create({
            'batch_id': batch.id, 'bottles': 653, 'litres': 500}).action_confirm()
        self.assertEqual(batch.state, 'bottled')
        self.assertEqual(self.wine.bottles_on_hand, 1653)
        lot = self.wine.bottle_product_id.stock_quant_ids.lot_id
        self.assertEqual(len(lot), 1)
        self.assertEqual(lot.wine_batch_id, batch)
        self.assertEqual(lot.wine_blocks, 'HV-B1 North 100%')

    def test_finish_in_manufacturing(self):
        """Orders can be finished from Manufacturing instead; the batch follows."""
        batch = self._batch(self.wine, self._grapes(self.shiraz_picks), 1300, finish=False)
        production = batch.sudo().production_ids.with_user(self.env.user)
        production.qty_producing = 1300
        production._set_qty_producing()
        production.move_raw_ids.picked = True
        production.button_mark_done()
        self.assertEqual(production.state, 'done')
        self.assertEqual(batch.state, 'cellar')
        self.assertEqual(batch.volume, 1300)
        self.env['vineyard.bottling'].create({
            'batch_id': batch.id, 'bottles': 100, 'litres': 75, 'leave_open': True}).action_confirm()
        self.assertEqual(self.wine.bottles_on_hand, 0)
        self.assertEqual(batch.production_count, 2)

    def test_blend(self):
        """A blend's origin follows each part back to its block, by volume."""
        shiraz = self._batch(self.wine, self._grapes(self.shiraz_picks), 1300)
        white = self.env['vineyard.wine'].create({'name': 'Viognier'})
        viognier = self._batch(white, self._grapes(self.viognier_picks), 1300)
        blend = self.env['vineyard.wine'].create({'name': 'Shiraz Viognier'})
        batch = self._batch(blend, [
            {'kind': 'wine', 'source_batch_id': shiraz.id, 'quantity': 950},
            {'kind': 'wine', 'source_batch_id': viognier.id, 'quantity': 50}], 1000)
        self.assertEqual(batch.variety_summary, 'Shiraz 95%, Viognier 5%')
        self.assertEqual(shiraz.volume, 350)
        self.assertEqual(viognier.volume, 1250)
        # Too much of a batch.
        with self.assertRaises(UserError):
            self._batch(blend, [{'kind': 'wine', 'source_batch_id': shiraz.id, 'quantity': 400}], 400)

    def test_blend_batches_of_the_same_wine(self):
        one = self._batch(self.wine, self._grapes(self.shiraz_picks[0]), 650)
        two = self._batch(self.wine, self._grapes(self.shiraz_picks[1]), 650)
        both = self._batch(self.wine, [
            {'kind': 'wine', 'source_batch_id': batch.id, 'quantity': 650} for batch in one + two], 1300)
        self.assertEqual(both.volume, 1300)
        self.assertEqual(self.wine.bulk_on_hand, 1300)
        self.assertEqual(both.block_summary, 'HV-B1 North 100%')

    def _port(self):
        spirit = self.env['product.product'].create({
            'name': 'Grape Spirit', 'uom_id': self.litre.id, 'is_storable': True})
        peel = self.env['product.product'].create({'name': 'Orange Peel', 'uom_id': self.gram.id, 'is_storable': True})
        recipe = self.env['vineyard.recipe'].create({
            'name': 'Tawny', 'line_ids': [
                (0, 0, {'kind': 'wine', 'variety_id': self.shiraz.id, 'quantity': 80, 'alcohol': 12}),
                (0, 0, {'kind': 'spirit', 'product_id': spirit.id, 'quantity': 20, 'alcohol': 42}),
                (0, 0, {'kind': 'ingredient', 'product_id': peel.id, 'quantity': 200, 'steep_days': 14})],
            'step_ids': [(0, 0, {'name': 'Infuse', 'days': 14}), (0, 0, {'name': 'Rest', 'days': 30})]})
        return recipe, spirit, peel

    def test_recipe(self):
        recipe, spirit, peel = self._port()
        self.assertEqual(recipe.volume, 100)
        self.assertAlmostEqual(recipe.alcohol, 18)
        self.assertEqual(recipe.total_days, 44)
        self.assertEqual(recipe.line_ids.mapped('percentage'), [80, 20, 0])
        self.assertEqual(recipe.line_ids[0].name, 'Shiraz')
        base = self._batch(self.wine, self._grapes(self.shiraz_picks), 1300)
        port = self.env['vineyard.wine'].create({'name': 'Old Tawny', 'recipe_id': recipe.id})
        batch = self.env['vineyard.wine.batch'].with_user(self.maker).create({
            'wine_id': port.id, 'planned_volume': 250})
        self.assertEqual(batch.recipe_id, recipe)
        batch.action_load_recipe()
        self.assertEqual(batch.source_ids.mapped('quantity'), [200, 50, 500])
        with self.assertRaises(UserError):  # which base wine?
            batch.action_make()
        batch.source_ids[0].source_batch_id = base
        location = self.env.company._vineyard_grape_location()
        self.env['stock.quant']._update_available_quantity(spirit, location, 100)
        self.env['stock.quant']._update_available_quantity(peel, location, 1000)
        batch.action_make()
        batch._finish(245)
        self.assertEqual(batch.volume, 245)
        self.assertEqual(base.volume, 1100)
        self.assertEqual(spirit.qty_available, 50)
        self.assertEqual(peel.qty_available, 500)
        self.assertEqual(batch.variety_summary, 'Shiraz 100%')

    def test_recipe_versions(self):
        recipe = self._port()[0]
        new = self.env['vineyard.recipe'].browse(recipe.action_new_version()['res_id'])
        self.assertEqual(new.display_name, 'Tawny (v2)')
        self.assertEqual(new.previous_id, recipe)
        self.assertFalse(recipe.active)
        self.assertEqual(len(new.line_ids), 3)
        self.assertEqual(new.line_ids.mapped('name'), recipe.line_ids.mapped('name'))
        self.assertEqual(new.copy().name, 'Tawny (copy)')

    def test_recipe_steps_become_work_orders(self):
        recipe = self._port()[0]
        workcenter = self.env['mrp.workcenter'].create({'name': 'Cellar'})
        recipe.step_ids[0].write({'workcenter_id': workcenter.id, 'minutes': 45})
        wine = self.env['vineyard.wine'].create({'name': 'Infused', 'recipe_id': recipe.id})
        batch = self._batch(wine, self._grapes(self.shiraz_picks), 1000, finish=False)
        workorder = batch.sudo().production_ids.workorder_ids
        self.assertEqual(workorder.mapped('name'), ['Infuse'])
        self.assertEqual(workorder.workcenter_id, workcenter)
        batch._finish(1000)
        self.assertEqual(workorder.state, 'done')

    def test_recipe_card(self):
        html = self.env['ir.actions.report']._render_qweb_html(
            'vineyard_winemaking.report_vineyard_recipe', self._port()[0].ids)[0].decode()
        self.assertIn('Orange Peel', html)

    def test_vessels(self):
        tanks = self.env['vineyard.vessel'].create([{'name': 'Tank 1', 'capacity': 500}, {'name': 'Tank 2', 'capacity': 2000}])
        batch = self._batch(self.wine, self._grapes(self.shiraz_picks), 1300, finish=False)
        batch.vessel_ids = tanks[0]
        self.assertIn('500', batch.vessel_warning)
        batch.vessel_ids = tanks[1]
        self.assertFalse(batch.vessel_warning)
        self.assertEqual(batch.movement_ids[0].from_vessels, 'Tank 1')
        self.assertEqual(batch.movement_ids[0].to_vessels, 'Tank 2')
        self.assertEqual(tanks.mapped('in_use'), [False, True])

    def test_sources_fixed_and_cancel(self):
        batch = self._batch(self.wine, self._grapes(self.shiraz_picks), 1300, finish=False)
        with self.assertRaises(UserError):
            batch.source_ids[0].quantity = 5
        with self.assertRaises(UserError):
            self.shiraz_picks.harvest_id.action_reopen()
        batch.action_cancel()
        self.assertEqual(batch.sudo().production_ids.state, 'cancel')
        batch.action_reset()
        batch.source_ids[0].quantity = 500
        batch.action_make()
        self.assertEqual(batch.state, 'making')
        batch._finish(900)
        self.assertEqual(batch.volume, 900)

    def test_permissions(self):
        hand = new_test_user(self.env, login='cellarhand', groups=(
            'base.group_user,vineyard_winemaking.group_wine_batch_edit_own,'
            'vineyard_winemaking.group_wine_view_all,vineyard_management.group_harvest_view_all'))
        batch = self._batch(self.wine, self._grapes(self.shiraz_picks), 1300, make=False, user=hand)
        with self.assertRaises(AccessError):
            batch.action_make()
        other = self._batch(self.wine, [], 10, make=False)
        with self.assertRaises(AccessError):
            other.with_user(hand).read(['name'])

    def test_wine_form_and_label(self):
        self.assertEqual(self.wine.display_name, '2027 Home Shiraz')
        self.assertAlmostEqual(self.wine.standard_drinks, 8.3, 1)
        with Form(self.env['vineyard.wine'].with_user(self.maker)) as form:
            form.name = 'Fizz'
        self.assertEqual(len(form.record.allocation_ids), 4)
        form.record.action_create_product()
        form.record.list_price = 30
        self.assertEqual(form.record.bottle_product_id.list_price, 30)
        with Form(self.env['vineyard.wine.batch'].with_user(self.maker)) as batch:
            batch.wine_id = form.record
            batch.planned_volume = 100
            with batch.source_ids.new() as source:
                source.kind = 'grapes'
                source.pick_id = self.shiraz_picks[0]
                self.assertEqual(source.quantity, 1000)
            with batch.reading_ids.new() as reading:
                reading.baume = 12.5
        with Form(self.env['vineyard.recipe'].with_user(self.maker)) as recipe:
            recipe.name = 'Mulled'
            with recipe.line_ids.new() as line:
                line.kind = 'wine'
                line.variety_id = self.shiraz
                line.quantity = 10
        self.assertEqual(recipe.record.volume, 10)
