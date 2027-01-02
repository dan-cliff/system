from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, freeze_time, new_test_user, tagged

from odoo.addons.custom_dashboard.models.shared_fields import shared_field_key


@tagged('post_install', '-at_install')
class TestDashboardSlicer(TransactionCase):
    """Partners and number sequences stand in for two apps' models: Company
    is the only shared field they have in common."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manager = new_test_user(
            cls.env, login='cds_manager', groups='base.group_user,custom_dashboard.group_dashboard_manager',
        )
        cls.viewer = new_test_user(
            cls.env, login='cds_viewer', groups='base.group_user,custom_dashboard.group_dashboard_user',
        )
        cls.dashboard = cls.env['custom.dashboard'].create({
            'name': 'Sliced', 'user_ids': [(4, cls.viewer.id)],
        })
        cls.company = cls.env.company
        cls.other_company = cls.env['res.company'].create({'name': 'CDS Other'})
        cls.be, cls.fr = cls.env.ref('base.be'), cls.env.ref('base.fr')
        cls.tag_a, cls.tag_b = cls.env['res.partner.category'].create([{'name': 'CDS A'}, {'name': 'CDS B'}])
        cls.partners = cls.env['res.partner'].create([
            {'name': 'CDS 1', 'country_id': cls.be.id, 'color': 1, 'is_company': True,
             'company_id': cls.company.id, 'category_id': [(6, 0, cls.tag_a.ids)]},
            {'name': 'CDS 2', 'country_id': cls.be.id, 'color': 2, 'company_id': cls.other_company.id,
             'category_id': [(6, 0, (cls.tag_a + cls.tag_b).ids)]},
            {'name': 'CDS 3', 'country_id': cls.fr.id, 'color': 3, 'company_id': cls.other_company.id},
            {'name': 'CDS 4', 'color': 4},
        ])
        cls.env['ir.sequence'].create([
            {'name': 'CDS 1', 'company_id': cls.company.id},
            {'name': 'CDS 2', 'company_id': cls.other_company.id},
            {'name': 'CDS 3', 'company_id': cls.other_company.id},
        ])
        cls.slicer = cls._widget('slicer', model=None)
        cls.kpi = cls._widget('kpi', domain="[('name', '=like', 'CDS _')]")
        cls.sequences = cls._widget('kpi', model='ir.sequence', domain="[('name', '=like', 'CDS _')]")

    @classmethod
    def _widget(cls, code, model='res.partner', **vals):
        return cls.env['custom.dashboard.widget'].create({
            'dashboard_id': cls.dashboard.id,
            'type_id': cls.env.ref('custom_dashboard.widget_type_%s' % code).id,
            'name': code,
            'model_id': cls.env['ir.model']._get(model).id if model else False,
            **vals,
        })

    def _line(self, field, model='res.partner', **vals):
        return self.env['custom.dashboard.slicer.field'].create({
            'slicer_id': self.slicer.id,
            'model_id': self.env['ir.model']._get(model).id,
            'field_id': self.env['ir.model.fields']._get(model, field).id,
            **vals,
        })

    def _value(self, widget, picks):
        slicers = {str(line.id): selection for line, selection in picks.items()}
        return widget.get_widget_data(slicers)[widget.id]['value']

    def _options(self, line, picks=None):
        slicers = {str(other.id): selection for other, selection in (picks or {}).items()}
        return self.slicer.get_widget_data(slicers)[self.slicer.id]['fields'][line.id]['options']

    # ------------------------------------------------------------------
    # Which widgets a field filters
    # ------------------------------------------------------------------
    def test_model_field_only_filters_its_own_model(self):
        country = self._line('country_id')
        picks = {country: {'values': [self.be.id]}}
        self.assertEqual(self._value(self.kpi, picks), 2)
        self.assertEqual(self._value(self.sequences, picks), 3)
        self.assertEqual(self.kpi._get_config()['slicer_field_ids'], country.ids)
        self.assertEqual(self.sequences._get_config()['slicer_field_ids'], [])

    def test_same_field_name_on_another_model_is_not_shared(self):
        # Both models have "name" and "active", but only shared fields cross over.
        active = self._line('active')
        self.assertFalse(active._target_field(self.env['ir.sequence']))

    def test_shared_field_filters_every_model(self):
        company = self._line('company_id')
        picks = {company: {'values': [self.other_company.id]}}
        self.assertEqual(self._value(self.kpi, picks), 2)
        self.assertEqual(self._value(self.sequences, picks), 2)
        self.assertEqual(self.sequences._get_config()['slicer_field_ids'], company.ids)

    def test_shared_field_recognition(self):
        fields = self.env['res.partner']._fields
        self.assertEqual(shared_field_key(fields['company_id']), 'company')
        # A salesperson is not labelled as the person responsible.
        self.assertIsNone(shared_field_key(fields['user_id']))
        self.assertIsNone(shared_field_key(fields['country_id']))

    def test_organisation_fields_are_shared(self):
        if 'org_division_id' not in self.env['res.partner']._fields:
            self.skipTest('org_structure is not installed')
        for name, key in (('org_division_id', 'division'), ('org_business_unit_id', 'business_unit'),
                          ('org_location_id', 'location'), ('org_department_id', 'department')):
            self.assertEqual(shared_field_key(self.env['res.partner']._fields[name]), key)

    # ------------------------------------------------------------------
    # Follow, replace, ignore
    # ------------------------------------------------------------------
    def test_widget_modes(self):
        country = self._line('country_id')
        picks = {country: {'values': [self.be.id, self.fr.id]}}
        self.kpi.domain = "[('name', '=', 'CDS 1')]"
        self.assertEqual(self._value(self.kpi, picks), 1)

        self.kpi.slicer_mode = 'override'
        expected = self.env['res.partner'].search_count([('country_id', 'in', (self.be + self.fr).ids)])
        self.assertGreaterEqual(expected, 3)
        self.assertEqual(self._value(self.kpi, picks), expected)
        # With nothing picked, the widget's own filter is back.
        self.assertEqual(self._value(self.kpi, {}), 1)

        self.kpi.slicer_mode = 'ignore'
        self.assertEqual(self._value(self.kpi, picks), 1)
        self.assertEqual(self.kpi._get_config()['slicer_field_ids'], [])

    def test_override_needs_a_slicer_that_concerns_the_widget(self):
        country = self._line('country_id')
        self.sequences.slicer_mode = 'override'
        self.assertEqual(self._value(self.sequences, {country: {'values': [self.be.id]}}), 3)

    def test_override_replaces_the_user_filter(self):
        login = self._line('login', model='res.users')
        users = self._widget('kpi', model='res.users', user_filter_scope='self')
        picks = {login: {'values': ['cds_manager', 'cds_viewer']}}
        self.assertEqual(self._value(users, picks), 0)
        users.slicer_mode = 'override'
        self.assertEqual(self._value(users, picks), 2)

    def test_data_names_the_slicer_fields_applied(self):
        country = self._line('country_id', name='Where')
        data = self.kpi.get_widget_data({country.id: {'values': [self.be.id]}})[self.kpi.id]
        self.assertEqual(data['filtered_by'], ['Where'])
        self.assertNotIn('filtered_by', self.kpi.get_widget_data({})[self.kpi.id])

    def test_form_explains_what_concerns_the_widget(self):
        self._line('country_id', name='Where')
        self._line('company_id', name='Firm')
        self.assertTrue(self.sequences.dashboard_has_slicer)
        self.assertIn('<li class="text-muted"><b>Where</b>', self.sequences.slicer_info)
        self.assertIn('<li class=""><b>Firm</b>', self.sequences.slicer_info)

    # ------------------------------------------------------------------
    # Kinds of fields
    # ------------------------------------------------------------------
    def test_value_kinds(self):
        country, tags = self._line('country_id'), self._line('category_id')
        is_company, name = self._line('is_company'), self._line('name')
        cases = [
            ({country: {'values': [False]}}, 1),
            ({country: {'values': [False, self.fr.id]}}, 2),
            ({tags: {'values': [self.tag_b.id]}}, 1),
            ({tags: {'values': self.tag_a.ids + self.tag_b.ids}}, 2),
            ({tags: {'values': [False]}}, 2),
            ({is_company: {'values': [True]}}, 1),
            ({is_company: {'values': [False]}}, 3),
            ({name: {'values': ['CDS 1', 'CDS 4']}}, 2),
            ({country: {'values': [self.be.id]}, is_company: {'values': [False]}}, 1),
        ]
        for picks, expected in cases:
            with self.subTest(picks=[(line.field_name, sel) for line, sel in picks.items()]):
                self.assertEqual(self._value(self.kpi, picks), expected)

    def test_number_range(self):
        color = self._line('color')
        self.assertEqual(self._value(self.kpi, {color: {'from': 2, 'to': 3}}), 2)
        self.assertEqual(self._value(self.kpi, {color: {'from': 2}}), 3)
        self.assertEqual(self._value(self.kpi, {color: {'to': 1.5}}), 1)

    def test_datetime_range_uses_whole_local_days(self):
        created = self._line('create_date')
        env = self.env(context=dict(self.env.context, tz='Australia/Melbourne'))
        selection = created._clean_selection({'from': '2026-07-01', 'to': '2026-07-01'})
        domain = created._selection_domain(env, 'create_date', selection)
        self.assertEqual([(op, str(value)) for _name, op, value in domain],
                         [('>=', '2026-06-30 14:00:00'), ('<', '2026-07-01 14:00:00')])

    @freeze_time('2026-08-12')  # a Wednesday
    def test_periods(self):
        line = self._line('create_date')
        env = self.env(context=dict(self.env.context, tz='UTC'))
        expected = {
            'today': ('2026-08-12', '2026-08-12'),
            'last_month': ('2026-07-01', '2026-07-31'),
            'this_quarter': ('2026-07-01', '2026-09-30'),
            'last_quarter': ('2026-04-01', '2026-06-30'),
            'this_year': ('2026-01-01', '2026-12-31'),
            'last_year': ('2025-01-01', '2025-12-31'),
            'last_7_days': ('2026-08-06', '2026-08-12'),
            'last_12_months': ('2025-08-13', '2026-08-12'),
            'next_7_days': ('2026-08-12', '2026-08-18'),
        }
        for period, bounds in expected.items():
            with self.subTest(period=period):
                self.assertEqual(tuple(str(day) for day in line._period_bounds(env, period)), bounds)
        for code, _label in line._fields['default_period'].selection:
            start, end = line._period_bounds(env, code)
            self.assertLessEqual(start, end)
        start, end = line._period_bounds(env, 'this_week')
        self.assertEqual((end - start).days, 6)
        self.assertTrue(str(start) <= '2026-08-12' <= str(end))

    def test_starting_period_applies_until_something_is_picked(self):
        self._line('create_date', default_period='last_year')
        self.assertEqual(self.kpi.get_widget_data()[self.kpi.id]['value'], 0)
        self.assertEqual(self.kpi.get_widget_data({})[self.kpi.id]['value'], 4)

    def test_bad_selections_are_ignored(self):
        country, color, created = self._line('country_id'), self._line('color'), self._line('create_date')
        bad = [
            {country: {'values': ['1', None, [1], {'a': 1}, True]}}, {country: {'values': 'x'}}, {country: ['x']},
            {color: {'from': 'x', 'to': True}}, {color: {'from': float('nan')}},
            {created: {'period': 'this_century'}}, {created: {'from': 'soon', 'to': 5}},
        ]
        for picks in bad:
            self.assertEqual(self._value(self.kpi, picks), 4)
        self.assertEqual(self.kpi.get_widget_data('nonsense')[self.kpi.id]['value'], 4)
        self.assertEqual(self._value(self.kpi, {created: {'from': '0001-01-01', 'to': '9999-12-31'}}), 4)

    def test_single_select_takes_one_value(self):
        country = self._line('country_id', single_select=True)
        self.assertEqual(self._value(self.kpi, {country: {'values': [self.fr.id, self.be.id]}}), 1)

    def test_other_dashboards_fields_are_ignored(self):
        other = self.dashboard.copy()
        foreign = self.env['custom.dashboard.slicer.field'].create({
            'slicer_id': other.widget_ids.filtered(lambda w: w.type_code == 'slicer').id,
            'model_id': self.env['ir.model']._get('res.partner').id,
            'field_id': self.env['ir.model.fields']._get('res.partner', 'country_id').id,
        })
        self.assertEqual(self._value(self.kpi, {foreign: {'values': [self.be.id]}}), 4)

    # ------------------------------------------------------------------
    # Values offered
    # ------------------------------------------------------------------
    def test_options_narrow_each_other_but_keep_picks(self):
        country, name = self._line('country_id'), self._line('name')
        ids = [option['value'] for option in self._options(country)]
        self.assertIn(self.be.id, ids)
        self.assertIn(self.fr.id, ids)
        picks = {name: {'values': ['CDS 3']}}
        self.assertEqual(self._options(country, picks), [{'value': self.fr.id, 'label': self.fr.display_name}])
        picks[country] = {'values': [self.be.id]}
        self.assertEqual({option['value'] for option in self._options(country, picks)}, {self.be.id, self.fr.id})

    def test_shared_options_come_from_every_model(self):
        third = self.env['res.company'].create({'name': 'CDS Third'})
        self.env['ir.sequence'].create({'name': 'CDS 9', 'company_id': third.id})
        company = self._line('company_id')
        self.assertIn(third.id, [option['value'] for option in self._options(company)])
        self.sequences.slicer_mode = 'ignore'
        self.assertNotIn(third.id, [option['value'] for option in self._options(company)])

    def test_made_up_picks_reveal_nothing(self):
        country = self._line('country_id')
        unused = self.env['res.country'].create({'name': 'CDS Secret', 'code': 'Q9'})
        options = self._options(country, {country: {'values': [unused.id]}})
        self.assertNotIn(unused.id, [option['value'] for option in options])

    # ------------------------------------------------------------------
    # Rights and configuration
    # ------------------------------------------------------------------
    def test_viewer_uses_but_cannot_change_slicers(self):
        country = self._line('country_id')
        dashboard = self.dashboard.with_user(self.viewer)
        configs = {config['id']: config for config in dashboard.get_dashboard()['widgets']}
        self.assertEqual([field['id'] for field in configs[self.slicer.id]['slicer_fields']], country.ids)
        data = (self.slicer + self.kpi).with_user(self.viewer).get_widget_data({country.id: {'values': [self.fr.id]}})
        self.assertTrue(data[self.slicer.id]['fields'][country.id]['options'])
        self.assertIn('value', data[self.kpi.id])
        with self.assertRaises(AccessError):
            country.with_user(self.viewer).control = 'list'
        outsider = new_test_user(
            self.env, login='cds_outsider', groups='base.group_user,custom_dashboard.group_dashboard_user')
        self.assertFalse(self.env['custom.dashboard.slicer.field'].with_user(outsider).search([]))

    def test_slicer_on_unreadable_model(self):
        params = self._line('key', model='ir.config_parameter')
        data = self.slicer.with_user(self.viewer).get_widget_data({})[self.slicer.id]
        self.assertFalse(data['fields'][params.id].get('options'))

    def test_empty_slicer_asks_for_fields(self):
        self.assertIn('error', self.slicer.get_widget_data()[self.slicer.id])

    def test_field_must_belong_to_model(self):
        with self.assertRaises(ValidationError):
            self._line('country_id').model_id = self.env['ir.model']._get('res.users')

    def test_copy_keeps_slicer_fields(self):
        self._line('country_id')
        copy = self.dashboard.copy()
        self.assertEqual(copy._slicer_fields().mapped('field_name'), ['country_id'])
        self.assertNotEqual(copy._slicer_fields(), self.dashboard._slicer_fields())
