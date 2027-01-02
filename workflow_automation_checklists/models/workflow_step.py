# Part of Cliff's Country Crafts. See LICENSE file for full copyright and licensing details.

import logging

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class WfStep(models.Model):
    _inherit = 'wf.step'

    step_type = fields.Selection(
        selection_add=[('create_checklist', 'Create Checklist'), ('update_record',)],
        ondelete={'create_checklist': 'cascade'},
    )
    checklist_value_ids = fields.One2many(
        'wf.step.checklist.value', 'step_id', string='Checklist Fields', copy=True,
    )
    checklist_template_missing = fields.Boolean(compute='_compute_checklist_template_missing')

    @api.depends('step_type', 'checklist_value_ids.field_name', 'checklist_value_ids.is_set')
    def _compute_checklist_template_missing(self):
        for step in self:
            step.checklist_template_missing = (
                step.step_type == 'create_checklist'
                and not any(v.field_name == 'template_id' and v.is_set for v in step.checklist_value_ids)
            )

    @api.model
    def _default_checklist_value_commands(self):
        """The usual fields, ready to fill in on a new Create Checklist step."""
        return [
            Command.create({'field_name': 'template_id', 'value_mode': 'absolute', 'sequence': 1}),
            Command.create({'field_name': 'checklist_date', 'value_mode': 'relative',
                            'relative_source': 'now', 'sequence': 2}),
            Command.create({'field_name': 'date_due', 'value_mode': 'absolute', 'sequence': 3}),
            Command.create({'field_name': 'user_id', 'value_mode': 'relative',
                            'relative_source': 'current_user', 'sequence': 4}),
        ]

    @api.model_create_multi
    def create(self, vals_list):
        # The visual editor creates the step first and opens its form after.
        for vals in vals_list:
            if vals.get('step_type') == 'create_checklist' and 'checklist_value_ids' not in vals:
                vals['checklist_value_ids'] = self._default_checklist_value_commands()
        return super().create(vals_list)

    @api.onchange('step_type')
    def _onchange_step_type_checklist(self):
        if self.step_type == 'create_checklist' and not self.checklist_value_ids:
            self.checklist_value_ids = self._default_checklist_value_commands()

    def _exec_extra_step(self, record, run_context):
        if self.step_type != 'create_checklist':
            return super()._exec_extra_step(record, run_context)
        # A workflow started by new checklists must not start itself again
        # with the checklist it creates.
        running = self.env.context.get('wf_create_checklist_steps', ())
        if self.id in running:
            return None, 'Skipped: this step created the checklist that started the workflow'
        checklist = self.with_context(
            wf_create_checklist_steps=(*running, self.id),
        )._create_checklist(record, run_context).with_env(self.env)
        return checklist, 'Checklist %s created (%s)' % (checklist.name, checklist.template_id.name)

    def _create_checklist(self, record, run_context):
        self.ensure_one()
        Checklist = self.env['checklist.checklist']
        vals = {}
        for value in self.checklist_value_ids:
            if value.field_name not in value._settable_fields():
                _logger.warning(
                    "wf.step '%s' — checklist field '%s' is not available; skipping",
                    self.name, value.field_name,
                )
                continue
            resolved = value._resolve(record, run_context)
            # Nothing to set: the checklist keeps its own default.
            if resolved is not None:
                vals[value.field_name] = resolved
        if not vals.get('template_id'):
            # Set here, so the template's questions are copied
            vals['template_id'] = Checklist._default_template().id
        if not vals['template_id']:
            raise UserError(_(
                "Workflow step '%s' has no checklist template: choose one in the step, or set a "
                "default template in the Checklists settings.", self.name,
            ))
        return Checklist.create(vals)
