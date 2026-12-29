import base64
import io

from PIL import Image

from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestOrgChart(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.group, cls.zoo = cls.env['res.company'].create([{'name': 'Group'}, {'name': 'Zoo'}])
        cls.shop = cls.env['res.company'].create({'name': 'Shop', 'parent_id': cls.group.id})
        companies = cls.group | cls.shop | cls.zoo
        cls.user = new_test_user(
            cls.env, login='org_chart_user', groups='base.group_system',
            company_id=cls.group.id, company_ids=[(6, 0, companies.ids)])
        cls.manager = new_test_user(cls.env, login='org_chart_manager', name='Jo Manager')

        def unit(model, name, **values):
            return cls.env[model].create({'name': name, **values})
        cls.retail = unit('org.division', 'Retail', company_id=cls.shop.id, code='RET',
                          manager_id=cls.manager.id)
        cls.animals = unit('org.division', 'Animals', company_id=cls.zoo.id)
        cls.online = unit('org.business.unit', 'Online', division_id=cls.retail.id)
        cls.stores = unit('org.business.unit', 'Stores', division_id=cls.retail.id)
        cls.keepers = unit('org.business.unit', 'Keepers', division_id=cls.animals.id)
        cls.north = unit('org.location', 'North', business_unit_id=cls.stores.id)
        cls.south = unit('org.location', 'South', business_unit_id=cls.stores.id)
        cls.sales = unit('org.department', 'Sales', location_id=cls.north.id)

    def _wizard(self, **values):
        return self.env['org.chart.wizard'].with_user(self.user).create({
            name: [(6, 0, value.ids)] if name.endswith('_ids') else value
            for name, value in values.items()})

    def _tree(self, **values):
        def as_dict(nodes):
            return {node.name: as_dict(node.children) for node in nodes}
        return as_dict(self._wizard(**values)._get_chart_roots())

    def test_everything(self):
        # Every company of the user, whatever the company switcher says.
        self.assertEqual(self._tree(), {
            'Group': {'Shop': {'Retail': {
                'Online': {}, 'Stores': {'North': {'Sales': {}}, 'South': {}}}}},
            'Zoo': {'Animals': {'Keepers': {}}},
        })

    def test_pickers_offer_all_own_companies(self):
        other = self.env['res.company'].create({'name': 'Not Mine'})
        hidden = self.env['org.division'].create({'name': 'Hidden', 'company_id': other.id})
        divisions = self.env['org.division'].with_user(self.user).with_context(
            allowed_company_ids=self.group.ids)
        self.assertFalse(divisions.search([]) & (self.retail | self.animals))
        found = divisions.with_context(org_all_companies=True).search([])
        self.assertEqual(found & (self.retail | self.animals), self.retail | self.animals)
        self.assertNotIn(hidden, found)

    def test_filters(self):
        self.assertEqual(self._tree(company_ids=self.zoo), {'Zoo': {'Animals': {'Keepers': {}}}})
        self.assertEqual(self._tree(company_ids=self.group), {'Group': {}})
        # What is above a selected unit shows where it belongs.
        self.assertEqual(self._tree(location_ids=self.north), {
            'Group': {'Shop': {'Retail': {'Stores': {'North': {'Sales': {}}}}}}})
        # Every selected unit shows, even without a match below it.
        self.assertEqual(self._tree(division_ids=self.retail | self.animals, location_ids=self.south), {
            'Group': {'Shop': {'Retail': {'Stores': {'South': {}}}}}, 'Zoo': {'Animals': {}}})

    def test_conflicting_filters(self):
        with self.assertRaisesRegex(UserError, 'North'):
            self._tree(division_ids=self.animals, location_ids=self.north)

    def test_disabled_level_and_archived(self):
        self.env['org.config']._set_config({'business_unit': {'enabled': False}})
        self.south.active = False
        self.assertEqual(self._tree(company_ids=self.shop), {
            'Shop': {'Retail': {'North': {'Sales': {}}}}})

    def test_details(self):
        values = {'company_ids': self.shop, 'division_ids': self.retail}

        def retail(**details):
            node = self._wizard(**values, **details)._get_chart_roots()[0].children[0]
            return node.name, node.meta
        self.assertEqual(retail(), ('Retail', ['Manager: Jo Manager']))
        self.assertEqual(
            retail(show_name=False, show_code=True, show_parent=True),
            ('', ['Code: RET', 'Manager: Jo Manager', 'Parent: Shop']))
        with self.assertRaises(UserError):
            self._wizard(show_name=False, show_manager=False).action_generate()

    def test_images(self):
        for page_size, expected in (('a5', (1748, 2480)), ('slide', (2250, 4000))):
            for file_format, pil_format in (('png', 'PNG'), ('jpg', 'JPEG')):
                wizard = self._wizard(page_size=page_size, file_format=file_format)
                action = wizard.action_generate()
                self.assertEqual(action['params']['wizard_id'], wizard.id)
                image = Image.open(io.BytesIO(base64.b64decode(wizard.with_context(bin_size=False).file_data)))
                self.assertEqual(image.format, pil_format)
                self.assertEqual(tuple(sorted(image.size)), expected)
        self.assertEqual(wizard.file_name, 'Organisation Chart - PowerPoint Slide.jpg')

    def test_pdf_sizes(self):
        for page_size, _label in self.env['org.chart.wizard']._fields['page_size'].selection:
            wizard = self._wizard(page_size=page_size)
            wizard.action_generate()
            self.assertTrue(base64.b64decode(wizard.file_data).startswith(b'%PDF'))

    def test_access(self):
        self.assertEqual(
            self.env['res.config.settings'].with_user(self.user).action_org_chart()['res_model'],
            'org.chart.wizard')
        with self.assertRaises(AccessError):
            self.env['org.chart.wizard'].with_user(self.manager).create({})
