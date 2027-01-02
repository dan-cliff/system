from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged

ARCH = """
<form>
    <header><field name="type" widget="statusbar"/></header>
    <field name="name"/>
    <field name="active"/>
    <field name="function" readonly="city == 'Locked'"/>
    <field name="street" readonly="1"/>
    <field name="city"/>
    <group invisible="city == 'Hidden'"><field name="ref" required="city == 'Strict'"/></group>
    <group invisible="1"><field name="street2"/></group>
    <field name="category_id" widget="many2many_tags"/>
    <field name="country_id"/>
    <field name="state_id" domain="[('country_id', '=', country_id)]"/>
    <field name="comment"/>
    <field name="color"/>
    <field name="zip" readonly="parent.x"/>
    <field name="child_ids"><list><field name="email"/></list></field>
</form>"""


class BulkUpdateCase(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.view = cls.env['ir.ui.view'].create({
            'name': 'bulk', 'model': 'res.partner', 'type': 'form', 'arch': ARCH, 'priority': 999})
        cls.partners = cls.env['res.partner'].create([
            {'name': f'Bulk {city}', 'city': city, 'ref': 'old'} for city in ('Open', 'Locked', 'Hidden', 'Strict')])
        cls.open, cls.locked, cls.hidden, cls.strict = cls.partners
        cls.Bulk = cls.env['bulk.update']

    def _apply(self, *changes, records=None, **kwargs):
        return self.Bulk.apply('res.partner', (records or self.partners).ids, [
            {'name': name, 'mode': mode, 'value': value} for name, mode, value in changes], self.view.id, **kwargs)


@tagged('post_install', '-at_install')
class TestBulkUpdate(BulkUpdateCase):

    def test_fields_of_the_form(self):
        names = {info['name'] for info in self.Bulk.get_fields('res.partner', self.partners.ids, self.view.id)}
        self.assertEqual(names, {'function', 'city', 'ref', 'category_id', 'country_id', 'state_id', 'color'})
        self.assertNotIn('function', {info['name'] for info in self.Bulk.get_fields(
            'res.partner', self.locked.ids, self.view.id)}, "locked on every record")

    def test_set_and_form_conditions(self):
        result = self._apply(('function', 'set', 'Boss'), ('ref', 'set', 'new'))
        self.assertEqual([p.function for p in self.partners], ['Boss', False, 'Boss', 'Boss'])
        self.assertEqual([p.ref for p in self.partners], ['new', 'new', 'old', 'new'])
        self.assertEqual(result['updated'], 4)
        self.assertEqual({row['name'] for row in result['skipped']}, {'Bulk Locked', 'Bulk Hidden'})

    def test_clear_keeps_required(self):
        result = self._apply(('ref', 'clear', False))
        self.assertEqual([p.ref for p in self.partners], [False, False, 'old', 'old'])
        self.assertEqual(result['updated'], 2)

    def test_add_remove_replace(self):
        one, two = self.env['res.partner.category'].create([{'name': 'One'}, {'name': 'Two'}])
        self.open.category_id = one
        self._apply(('category_id', 'add', two.ids))
        self.assertEqual(self.open.category_id, one | two)
        self._apply(('category_id', 'remove', one.ids))
        self.assertEqual(self.open.category_id, two)
        self._apply(('category_id', 'set', one.ids))
        self.assertEqual(self.open.category_id, one)
        with self.assertRaises(UserError):
            self._apply(('category_id', 'add', []))

    def test_domain_of_the_record(self):
        state = self.env.ref('base.state_au_1')
        self.open.country_id = state.country_id
        result = self._apply(('state_id', 'set', state.id), records=self.open | self.locked)
        self.assertEqual((self.open.state_id, bool(self.locked.state_id)), (state, False))
        self.assertEqual([row['name'] for row in result['skipped']], ['Bulk Locked'])

    def test_only_offered_fields(self):
        for name in ('name', 'street', 'street2', 'type', 'active', 'email', 'user_ids', 'zip_nope'):
            with self.assertRaises(AccessError, msg=name):
                self._apply((name, 'set', 'x'))

    def test_all_or_nothing(self):
        Partner = type(self.env['res.partner'])
        write = Partner.write

        def failing(records, vals):
            if self.strict in records:
                raise UserError('no')
            return write(records, vals)
        with patch.object(Partner, 'write', failing), self.assertRaises(UserError), self.env.cr.savepoint():
            self._apply(('function', 'set', 'Boss'))
        self.partners.invalidate_recordset()
        self.assertFalse(any(self.partners.mapped('function')))

    def test_rights(self):
        user = new_test_user(self.env, 'bulk_reader', groups='base.group_user,bulk_update.group_bulk_update')
        Bulk = self.Bulk.with_user(user)
        self.assertFalse(Bulk.has_fields('res.partner', self.view.id))
        with self.assertRaises(AccessError):
            Bulk.apply('res.partner', self.open.ids, [{'name': 'city', 'mode': 'set', 'value': 'X'}], self.view.id)
        editor = new_test_user(self.env, 'bulk_editor', groups='base.group_user,base.group_partner_manager,bulk_update.group_bulk_update')
        self.env['ir.rule'].create({
            'name': 'not this one', 'model_id': self.env['ir.model']._get('res.partner').id, 'perm_read': False,
            'domain_force': f"[('id', '!=', {self.hidden.id})]"})
        result = self.Bulk.with_user(editor).apply(
            'res.partner', (self.open | self.hidden).ids, [{'name': 'city', 'mode': 'set', 'value': 'X'}], self.view.id)
        self.assertEqual((self.open.city, self.hidden.city, result['updated']), ('X', 'Hidden', 1))

    def test_permission(self):
        """Being able to edit the records isn't enough."""
        editor = new_test_user(self.env, 'bulk_no', groups='base.group_user,base.group_partner_manager')
        Bulk = self.Bulk.with_user(editor)
        change = [{'name': 'city', 'mode': 'set', 'value': 'X'}]
        self.assertFalse(Bulk.has_fields('res.partner', self.view.id))
        self.assertFalse(Bulk.get_fields('res.partner', self.open.ids, self.view.id))
        with self.assertRaises(AccessError):
            Bulk.apply('res.partner', self.open.ids, change, self.view.id)
        editor.group_ids += self.env.ref('bulk_update.group_bulk_update')
        self.assertTrue(Bulk.has_fields('res.partner', self.view.id))
        Bulk.apply('res.partner', self.open.ids, change, self.view.id)
        self.assertEqual(self.open.city, 'X')
        admin = new_test_user(self.env, 'bulk_admin', groups='base.group_system')
        self.assertTrue(admin.has_group('bulk_update.group_bulk_update'))

    def test_model_attributes(self):
        Partner = self.env.registry['res.partner']
        with patch.object(Partner, '_bulk_update', False, create=True):
            self.assertFalse(self.Bulk.has_fields('res.partner', self.view.id))
        with patch.object(Partner, '_bulk_update_exclude', ('ref',), create=True):
            self.assertNotIn('ref', self.Bulk._bulk_fields('res.partner', self.view.id))
        with patch.object(Partner, '_bulk_update_fields', ('website', 'ref'), create=True):
            self.assertEqual(list(self.Bulk._bulk_fields('res.partner', self.view.id)), ['website', 'ref'])

    def test_unique_fields_are_left_out(self):
        fields = self.Bulk._bulk_fields('res.lang')
        self.assertIn('direction', fields)
        self.assertNotIn('code', fields)

    def test_technical_models(self):
        for model in ('res.users', 'ir.rule', 'ir.config_parameter', 'res.groups', 'res.company', 'nope'):
            self.assertFalse(self.Bulk.has_fields(model), model)


@tagged('post_install', '-at_install')
class TestBulkUpdateList(BulkUpdateCase, HttpCase):

    def test_list(self):
        """Select records, change two fields, and see them saved."""
        list_view = self.env['ir.ui.view'].create({
            'name': 'bulk list', 'model': 'res.partner', 'type': 'list',
            'arch': '<list><field name="name"/><field name="city"/></list>', 'priority': 999})
        tag = self.env['res.partner.category'].create({'name': 'Bulk tag'})
        action = self.env['ir.actions.act_window'].create({
            'name': 'Bulk', 'res_model': 'res.partner', 'domain': [('id', 'in', self.partners.ids)],
            'view_ids': [(0, 0, {'view_mode': 'list', 'view_id': list_view.id}),
                         (0, 0, {'view_mode': 'form', 'view_id': self.view.id})]})
        self.env.ref('base.user_admin').password = 'admin'
        self.browser_js(f'/odoo/action-{action.id}', """
            const wait = async (test) => { for (let i = 0; i < 100; i++) { const r = test(); if (r) return r;
                await new Promise((d) => setTimeout(d, 100)); } throw new Error("timeout: " + test); };
            const $ = (s) => document.querySelector(s);
            const option = async (text) => (await wait(() => [...document.querySelectorAll(
                '.o_select_menu_item, .o-autocomplete--dropdown-item')].find((e) => e.textContent.trim() === text))).click();
            const type = (el, value) => { el.focus(); el.value = value;
                el.dispatchEvent(new Event('input', { bubbles: true })); };
            (async () => {
                (await wait(() => $('.o_list_record_selector input'))).click();
                (await wait(() => $('.o_bulk_update_button'))).click();
                (await wait(() => $('.o_bulk_update_add .o_select_menu_toggler, .o_bulk_update_add input'))).click();
                await option('City');
                type(await wait(() => $('[data-field=city] input')), 'Ballarat');
                $('.o_bulk_update_add .o_select_menu_toggler, .o_bulk_update_add input').click();
                await option('Tags');
                const tags = await wait(() => $('[data-field=category_id] input'));
                tags.click(); type(tags, 'Bulk t');
                await option('Bulk tag');
                await wait(() => $('[data-field=category_id] .o_tag'));
                $('.o_bulk_update_apply').click();
                await wait(() => !$('.o_bulk_update') && [...document.querySelectorAll('.o_data_cell')]
                    .filter((e) => e.textContent === 'Ballarat').length === 4);
                console.log('test successful');
            })().catch((e) => console.error(e.message));
            """, ready="true", login='admin')
        self.assertEqual(set(self.partners.mapped('city')), {'Ballarat'})
        self.assertEqual(self.partners.category_id, tag)
