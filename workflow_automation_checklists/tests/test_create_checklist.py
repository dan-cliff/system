from datetime import date, datetime

from freezegun import freeze_time

from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged


# post_install: workflow triggers are only active once the registry is loaded
@tagged('post_install', '-at_install', 'workflow_automation', 'workflow_checklists')
class TestCreateChecklist(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.runner, cls.other = cls.env['res.users'].create([
            {'name': name, 'login': name, 'tz': 'Australia/Melbourne'}
            for name in ('wfc_runner', 'wfc_other')
        ])
        cls.template = cls.env['checklist.template'].create({
            'name': 'WF Template',
            'question_ids': [(0, 0, {'name': 'Q1', 'question_type': 'text'})],
        })
        cls.partner = cls.env['res.partner'].create({'name': 'A & B', 'user_id': cls.other.id})
        cls.wf = cls._workflow('res.partner')

    @classmethod
    def _workflow(cls, model, trigger='manual'):
        return cls.env['wf.automation'].create({
            'name': 'WF', 'trigger': trigger, 'log_level': 'all',
            'model_id': cls.env['ir.model']._get(model).id,
        })

    def _step(self, wf=None, **values):
        """A step setting each checklist field to the given value-line vals."""
        values.setdefault('template_id', {'value_record_id': self.template.id})
        return self.env['wf.step'].create({
            'workflow_id': (wf or self.wf).id, 'name': 'Checklist', 'step_type': 'create_checklist',
            'store_result_var': 'checklist',
            'checklist_value_ids': [(0, 0, dict(vals, field_name=name)) for name, vals in values.items()],
        })

    def _run(self, step, record=None, variables=None):
        ctx = {'variables': dict(variables or {})}
        record = (record or self.partner).with_user(self.runner).sudo()
        self.assertEqual(step.with_user(self.runner).sudo()._execute(record, ctx), 'continue')
        return ctx['variables']['checklist']

    def test_editor_defaults(self):
        """A step added in the visual editor starts with the usual fields."""
        step = self.env['wf.step'].create({
            'workflow_id': self.wf.id, 'name': 'New', 'step_type': 'create_checklist',
            'store_result_var': 'checklist',
        })
        lines = {v.field_name: v for v in step.checklist_value_ids}
        self.assertEqual(set(lines), {'template_id', 'checklist_date', 'date_due', 'user_id'})
        self.assertTrue(step.checklist_template_missing)
        lines['template_id'].value_record_id = self.template.id
        self.assertFalse(step.checklist_template_missing)
        self.assertEqual(lines['template_id'].value_summary, 'WF Template')
        checklist = self._run(step)
        self.assertEqual(checklist.user_id, self.runner)
        self.assertFalse(checklist.date_due)
        self.assertEqual(checklist.line_ids.mapped('name'), ['Q1'])
        copy = self.env['wf.step'].browse(step.action_duplicate())
        self.assertEqual(copy.checklist_value_ids.mapped('value_summary'),
                         step.checklist_value_ids.mapped('value_summary'))

    def test_absolute_values(self):
        checklist = self._run(self._step(
            checklist_date={'value_date': '2026-03-04'},
            date_due={'value_date': '2026-04-05'},
            user_id={'value_record_id': self.other.id},
            column_count={'value_selection': 'column_count:2'},
            notes={'value_html': '<p>Hello</p>'},
        ))
        self.assertEqual(checklist.checklist_date, date(2026, 3, 4))
        self.assertEqual(checklist.date_due, date(2026, 4, 5))
        self.assertEqual(checklist.user_id, self.other)
        self.assertEqual(checklist.column_count, '2')
        self.assertIn('Hello', checklist.notes)

    @freeze_time('2026-03-04 20:00:00')
    def test_relative_values(self):
        """Dates use the user's time zone: it is already the 5th in Melbourne."""
        rel = {'value_mode': 'relative'}
        step = self._step(
            checklist_date=dict(rel, relative_source='now'),
            date_due=dict(rel, relative_source='now', date_offset=2, date_offset_unit='weeks'),
            user_id=dict(rel, relative_source='record_field', record_field_path='user_id'),
            company_id=dict(rel, relative_source='current_company'),
            notes=dict(rel, relative_source='text', value_html='<p>For {{object.name}}</p>'),
        )
        checklist = self._run(step)
        self.assertEqual(checklist.checklist_date, date(2026, 3, 5))
        self.assertEqual(checklist.date_due, date(2026, 3, 19))
        self.assertEqual(checklist.user_id, self.other)
        self.assertEqual(checklist.company_id, self.runner.company_id)
        self.assertIn('For A &amp; B', checklist.notes)
        due = step.checklist_value_ids.filtered(lambda v: v.field_name == 'date_due')
        self.assertEqual(due.value_summary, '2 weeks after: When the Workflow Runs')

    def test_relative_date_from_record_and_variable(self):
        rel = {'value_mode': 'relative'}
        self.env.cr.execute(
            "UPDATE res_partner SET create_date = '2026-03-31 20:00:00' WHERE id = %s", [self.partner.id])
        self.partner.invalidate_recordset()
        checklist = self._run(self._step(
            checklist_date=dict(rel, relative_source='record_field', record_field_path='create_date',
                                date_offset=1, date_offset_unit='months', date_offset_direction='before'),
            date_due=dict(rel, relative_source='variable', variable_name='due', date_offset=1),
            user_id=dict(rel, relative_source='variable', variable_name='who'),
        ), variables={'due': '2026-05-01', 'who': self.other})
        self.assertEqual(checklist.checklist_date, date(2026, 3, 1))
        self.assertEqual(checklist.date_due, date(2026, 5, 2))
        self.assertEqual(checklist.user_id, self.other)

    def test_empty_relative_value_keeps_default(self):
        self.partner.user_id = False
        checklist = self._run(self._step(user_id={
            'value_mode': 'relative', 'relative_source': 'record_field', 'record_field_path': 'user_id',
        }))
        self.assertEqual(checklist.user_id, self.runner)

    def test_trigger_record_itself(self):
        """The template can be the record the workflow runs on."""
        step = self._step(self._workflow('checklist.template'),
                          template_id={'value_mode': 'relative', 'relative_source': 'record'})
        self.assertEqual(self._run(step, self.template).template_id, self.template)

    def test_invalid_relative_values(self):
        rel = {'value_mode': 'relative'}
        for name, vals in [
            ('user_id', dict(rel, relative_source='record_field', record_field_path='parent_id')),
            ('user_id', dict(rel, relative_source='record_field', record_field_path='nope')),
            ('user_id', dict(rel, relative_source='record_field')),
            ('user_id', dict(rel, relative_source='now')),
            ('date_due', dict(rel, relative_source='variable')),
        ]:
            with self.assertRaises(ValidationError), self.cr.savepoint():
                self._step(**{name: vals})

    def test_no_template_fails(self):
        self.env['ir.config_parameter'].sudo().set_param('checklists.default_template_id', False)
        step = self._step(template_id={})
        with self.assertLogs('odoo.addons.workflow_automation.models.workflow_step', 'ERROR'):
            self.assertEqual(step.sudo()._execute(self.partner, {'variables': {}}), 'error')

    def test_does_not_start_itself_again(self):
        """A workflow on new checklists creates one checklist, not endless ones."""
        self.addCleanup(self.env['wf.automation']._unregister_hook)
        wf = self._workflow('checklist.checklist', 'on_create')
        self._step(wf)
        Checklist = self.env['checklist.checklist']
        domain = [('template_id', '=', self.template.id)]
        Checklist.create({'template_id': self.template.id})
        self.assertEqual(Checklist.search_count(domain), 2)

    def test_without_record(self):
        """Scheduled workflows without a model can create checklists."""
        step = self._step(user_id={'value_record_id': self.other.id})
        ctx = {'variables': {}}
        self.assertEqual(step._execute_modelless(ctx), 'continue')
        self.assertEqual(ctx['variables']['checklist'].user_id, self.other)

    def test_datetime_conversion(self):
        """Datetime fields other modules add get UTC values."""
        value = self._step().checklist_value_ids.with_user(self.runner).sudo().new({
            'field_type': 'datetime', 'date_offset': 3, 'date_offset_unit': 'hours',
        })
        self.assertEqual(value._offset_date(datetime(2026, 3, 4, 20)), datetime(2026, 3, 4, 23))
