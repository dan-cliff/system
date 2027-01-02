import logging

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models, tools
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools.safe_eval import datetime as safe_datetime
from odoo.tools.safe_eval import safe_eval, time as safe_time

_logger = logging.getLogger(__name__)

BATCH_SIZE = 200
MESSAGE_STEPS = {'send_email': 'email', 'send_sms': 'sms'}
# These run code or change any record, so only administrators add them.
ADMIN_STEPS = {'server_action', 'run_workflow'}
CONTROL_FIELDS = {'state', 'sender_user_id', 'started_date'}
EVENT_TRIGGERS = ('opened', 'clicked', 'replied', 'bounced')
NEGATIVE_TRIGGERS = {'not_opened': 'open_date', 'not_clicked': 'click_date', 'not_replied': 'reply_date'}


class AdvancedMarketingAutomation(models.Model):
    """A flow of messages and actions, drawn in the visual editor."""
    _name = 'advanced.marketing.automation'
    _description = 'Marketing Automation'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'advanced.marketing.audience.mixin']
    _order = 'id desc'
    _org_form_company = True

    name = fields.Char(required=True, tracking=True)
    active = fields.Boolean(default=True)
    color = fields.Integer()
    state = fields.Selection([
        ('draft', "Draft"), ('running', "Running"), ('paused', "Paused"), ('stopped', "Stopped"),
    ], string="Status", default='draft', required=True, readonly=True, copy=False, tracking=True, index=True,
        group_expand=True)
    company_id = fields.Many2one(
        'res.company', required=True, default=lambda self: self.env.company, index=True)
    responsible_person_id = fields.Many2one(
        'res.users', string="Responsible Person", default=lambda self: self.env.user,
        domain="[('share', '=', False)]", tracking=True, index=True)
    campaign_id = fields.Many2one('advanced.marketing.campaign', string="Campaign", ondelete='set null', index=True)
    tag_ids = fields.Many2many('advanced.marketing.tag', string="Tags")
    description = fields.Text()
    include_existing = fields.Boolean(
        "Include Existing Recipients", default=True,
        help="On: everyone who matches the audience when the automation starts goes through it. "
             "Off: only people added afterwards, as for a welcome flow.")
    exit_on_mismatch = fields.Boolean(
        "Leave When No Longer Matching", default=True,
        help="Stop for a recipient who unsubscribed or no longer matches the audience.")
    started_date = fields.Datetime("Started On", readonly=True, copy=False)

    canvas_zoom = fields.Float(default=1.0)
    canvas_pan_x = fields.Float(default=80.0)
    canvas_pan_y = fields.Float(default=80.0)
    step_ids = fields.One2many('advanced.marketing.step', 'automation_id', string="Steps",
                               context={'active_test': False})
    connection_ids = fields.One2many('advanced.marketing.step.connection', 'automation_id', string="Connections")
    participant_ids = fields.One2many('advanced.marketing.participant', 'automation_id', string="Participants")
    step_count = fields.Integer("Steps in Flow", compute='_compute_counts')
    participant_count = fields.Integer("All Participants", compute='_compute_counts')
    running_count = fields.Integer("In Progress", compute='_compute_counts')
    completed_count = fields.Integer("Completed", compute='_compute_counts')
    sent_count = fields.Integer("Messages Sent", compute='_compute_counts')
    open_rate = fields.Float("Opened (%)", compute='_compute_counts')
    click_rate = fields.Float("Clicked (%)", compute='_compute_counts')

    def _compute_counts(self):
        participants = {}
        for automation, state, count in self.env['advanced.marketing.participant']._read_group(
                [('automation_id', 'in', self.ids), ('is_test', '=', False)], ['automation_id', 'state'], ['__count']):
            participants.setdefault(automation.id, {})[state] = count
        steps = dict(self.env['advanced.marketing.step']._read_group(
            [('automation_id', 'in', self.ids), ('step_type', '!=', 'start')], ['automation_id'], ['__count']))
        stats = self.env['advanced.marketing.trace']._statistics('automation_id', self.ids)
        for automation in self:
            states = participants.get(automation.id, {})
            values = stats.get(automation.id, {})
            automation.step_count = steps.get(automation, 0)
            automation.participant_count = sum(states.values())
            automation.running_count = states.get('running', 0)
            automation.completed_count = states.get('done', 0)
            automation.sent_count = values.get('sent', 0)
            automation.open_rate = values.get('open_rate', 0)
            automation.click_rate = values.get('click_rate', 0)

    # ------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            vals_list = [{k: v for k, v in vals.items() if k not in CONTROL_FIELDS} for vals in vals_list]
        automations = super().create(vals_list)
        for automation in automations:
            if not automation.step_ids.filtered(lambda s: s.step_type == 'start'):
                self.env['advanced.marketing.step'].create({
                    'automation_id': automation.id, 'step_type': 'start', 'name': _("Start"),
                    'canvas_x': 80, 'canvas_y': 160, 'sequence': 0})
        return automations

    def write(self, vals):
        if not self.env.su:
            if CONTROL_FIELDS & vals.keys():
                raise AccessError(_("Use the Launch, Pause and Stop buttons to change an automation's status."))
            if {'audience_type', 'list_ids', 'audience_model_id', 'audience_domain', 'company_id'} & vals.keys():
                self._check_editable()
                if 'audience_type' in vals or 'audience_model_id' in vals:
                    if any(a.participant_ids for a in self.sudo()):
                        raise UserError(_("The kind of recipients can't change once people went through the automation."))
        res = super().write(vals)
        shared = {k: vals[k] for k in ('campaign_id', 'company_id', 'responsible_person_id') if k in vals}
        if {'audience_type', 'audience_model_id'} & vals.keys() or shared:
            self.step_ids._sync_mailing()
        return res

    def unlink(self):
        if any(a.sudo().state == 'running' for a in self):
            raise UserError(_("Pause or stop a running automation before you delete it."))
        # not left to the database: steps and their messages point at each other
        self.check_access('unlink')
        self.sudo().step_ids.with_context(am_delete_automation=True).unlink()
        return super().unlink()

    def _check_editable(self):
        """A running flow sends by itself, so only people who may launch it change it."""
        if self.env.su:
            return
        if any(a.sudo().state == 'running' for a in self) and not self.env.user.has_group(
                'advanced_marketing.group_am_automation_launch'):
            raise AccessError(_("This automation is running. Ask someone who may launch automations to change it, "
                                "or to pause it first."))

    def copy(self, default=None):
        automations = super().copy(default)
        for old, new in zip(self, automations):
            old._copy_flow(new)
        return automations

    def copy_data(self, default=None):
        return [dict(vals, name=_("%s (copy)", automation.name))
                for automation, vals in zip(self, super().copy_data(default))]

    def _copy_flow(self, new):
        self.ensure_one()
        start = new.step_ids.filtered(lambda s: s.step_type == 'start')
        steps = {}
        for step in self.step_ids:
            if step.step_type == 'start':
                start.write({'canvas_x': step.canvas_x, 'canvas_y': step.canvas_y})
                steps[step] = start
            else:
                steps[step] = step.copy({'automation_id': new.id, 'name': step.name})
        for connection in self.connection_ids:
            connection.copy({'from_step_id': steps[connection.from_step_id].id,
                             'to_step_id': steps[connection.to_step_id].id})

    # ------------------------------------------------------------
    # Buttons
    # ------------------------------------------------------------

    def _check_may_launch(self):
        if not self.env.su and not self.env.user.has_group('advanced_marketing.group_am_automation_launch'):
            raise AccessError(_("You need the \"Automations: Launch\" permission to start or stop automations."))
        self.check_access('read')

    def _check_flow(self):
        """Everything that would make the flow fail halfway, told before it starts."""
        for automation in self:
            problems = []
            if automation.audience_type == 'lists' and not automation.list_ids:
                problems.append(_("Choose at least one mailing list."))
            if automation.audience_type == 'records' and not automation.audience_model_id:
                problems.append(_("Choose the recipients."))
            steps = automation.step_ids.filtered('active')
            todo = steps.filtered(lambda s: s.step_type == 'start')
            reached = todo
            while todo:
                todo = todo.out_connection_ids.to_step_id.filtered('active') - reached
                reached |= todo
            if len(reached) < 2:
                problems.append(_("Connect at least one step to Start in the flow."))
            for step in steps - reached:
                problems.append(_("\"%s\" is not connected: nothing leads to it from Start.", step.name))
            for step in reached:
                problems += [f'"{step.name}": {problem}' for problem in step._problems()]
            if problems:
                raise UserError(_("\"%(name)s\" can't be launched yet:\n%(problems)s", name=automation.name,
                                  problems='\n'.join(f'- {problem}' for problem in problems)))

    def action_launch(self):
        self._check_may_launch()
        self.sudo().write({'sender_user_id': self.env.user.id})
        self._check_flow()
        for automation in self.sudo():
            automation.write({
                'state': 'running', 'started_date': automation.started_date or fields.Datetime.now()})
        self.env.ref('advanced_marketing.ir_cron_am_automations').sudo()._trigger()

    def action_pause(self):
        self._check_may_launch()
        self.sudo().filtered(lambda a: a.state == 'running').state = 'paused'

    def action_stop(self):
        self._check_may_launch()
        automations = self.sudo().filtered(lambda a: a.state in ('running', 'paused'))
        automations.state = 'stopped'
        automations.participant_ids.filtered(lambda p: p.state == 'running')._leave('stopped')

    def action_open_canvas(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.client',
            'tag': 'advanced_marketing.canvas',
            'name': self.name,
            'params': {'automation_id': self.id},
            'context': {'automation_id': self.id},
        }

    def action_test(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _("Test the Flow"), 'target': 'new',
            'res_model': 'advanced.marketing.automation.test', 'views': [(False, 'form')],
            'context': {'default_automation_id': self.id},
        }

    def _action_open(self, xmlid):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(xmlid)
        action['domain'] = [('automation_id', '=', self.id)]
        action['context'] = {}
        return action

    def action_open_participants(self):
        return self._action_open('advanced_marketing.action_am_participant')

    def action_open_traces(self):
        return self._action_open('advanced_marketing.action_am_trace')

    # ------------------------------------------------------------
    # Engine
    # ------------------------------------------------------------

    @api.model
    def _cron_run(self):
        """Take in new participants, then carry out every step that is due."""
        Cron = self.env['ir.cron']
        for automation in self.search([('state', '=', 'running')]):
            try:
                with self.env.cr.savepoint():
                    automation._enrol_participants()
            except Exception:
                _logger.exception("Marketing automation %s: taking in participants failed", automation.id)
            Cron._commit_progress()
        Run = self.env['advanced.marketing.run']
        while runs := Run._due(limit=BATCH_SIZE):
            runs.with_context(marketing_auto_commit=not tools.config['test_enable'])._execute()
            if not Cron._commit_progress(len(runs)):
                self.env.ref('advanced_marketing.ir_cron_am_automations')._trigger()
                return
        upcoming = Run.search([('state', '=', 'scheduled'), ('participant_id.automation_id.state', '=', 'running')],
                              order='schedule_date', limit=1)
        if upcoming:
            self.env.ref('advanced_marketing.ir_cron_am_automations')._trigger(at=upcoming.schedule_date)

    def _enrol_domain(self):
        """Only recipients added since the start, when existing ones are left out."""
        self.ensure_one()
        return [] if self.include_existing else [('create_date', '>=', self.started_date)]

    def _enrol_participants(self):
        self.ensure_one()
        Participant = self.env['advanced.marketing.participant']
        records = self._audience_search(self._enrol_domain())
        known = Participant.search([('automation_id', '=', self.id), ('is_test', '=', False)])
        known_ids = set(known.mapped('res_id'))
        addresses = set(known.filtered('address').mapped('address'))
        for ids in tools.split_every(1000, [rid for rid in records.ids if rid not in known_ids]):
            vals_list = []
            for record in records.browse(ids):
                values = self._recipient_values(record)
                address = values['email'] or values['phone']
                if address and address in addresses:
                    continue  # the same person under another record
                addresses.add(address)
                vals_list.append({'automation_id': self.id, 'res_model': record._name, 'res_id': record.id,
                                  'name': values['name'], 'address': address})
            Participant.create(vals_list)._begin()

    def _start_step(self):
        self.ensure_one()
        return self.step_ids.filtered(lambda s: s.step_type == 'start')[:1]


class AdvancedMarketingStep(models.Model):
    _name = 'advanced.marketing.step'
    _description = 'Automation Step'
    _order = 'sequence, id'

    automation_id = fields.Many2one('advanced.marketing.automation', required=True, ondelete='cascade', index=True)
    automation_state = fields.Selection(related='automation_id.state', string="Automation Status")
    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    # Icons and colours: static/src/canvas/marketing_canvas.js
    step_type = fields.Selection([
        ('start', "Start"), ('send_email', "Send Email"), ('send_sms', "Send SMS"), ('condition', "Condition"),
        ('add_to_list', "Add to List"), ('remove_from_list', "Remove from List"), ('add_tag', "Add Tag"),
        ('create_activity', "Plan an Activity"), ('server_action', "Run a Server Action"),
        ('run_workflow', "Run a Workflow"), ('stop', "Stop"),
    ], required=True, default='send_email')
    canvas_x = fields.Float(default=100.0)
    canvas_y = fields.Float(default=100.0)
    audience_model = fields.Char(related='automation_id.audience_model', string="Recipients Model")
    audience_model_id = fields.Many2one('ir.model', compute='_compute_audience_model_id')

    mailing_id = fields.Many2one('advanced.marketing.mailing', string="Message", readonly=True, copy=False,
                                 ondelete='set null')
    mailing_subject = fields.Char(related='mailing_id.subject', string="Subject", readonly=False)
    sms_body = fields.Text(related='mailing_id.sms_body', string="Text Message", readonly=False)
    condition_domain = fields.Char("Condition", default='[]',
                                   help="Recipients matching it follow \"Yes\", the others \"No\".")
    list_ids = fields.Many2many('advanced.marketing.list', string="Mailing Lists")
    tag_ids = fields.Many2many('advanced.marketing.tag', string="Tags")
    activity_type_id = fields.Many2one('mail.activity.type', string="Activity Type")
    activity_summary = fields.Char("Summary")
    activity_note = fields.Text("Note")
    activity_user_id = fields.Many2one('res.users', string="Assigned To", domain="[('share', '=', False)]")
    activity_days = fields.Integer("Due In (Days)", default=1)
    server_action_id = fields.Many2one('ir.actions.server', string="Server Action", ondelete='restrict',
                                       groups='advanced_marketing.group_am_admin')
    workflow_id = fields.Many2one('wf.automation', string="Workflow", ondelete='restrict',
                                  groups='advanced_marketing.group_am_admin')

    out_connection_ids = fields.One2many('advanced.marketing.step.connection', 'from_step_id', string="Next Steps")
    in_connection_ids = fields.One2many('advanced.marketing.step.connection', 'to_step_id', string="Previous Steps")
    run_ids = fields.One2many('advanced.marketing.run', 'step_id', string="Runs")
    # shown on the nodes of the visual editor
    stat_done = fields.Integer("Done", compute='_compute_statistics')
    stat_waiting = fields.Integer("Waiting", compute='_compute_statistics')
    stat_failed = fields.Integer("Failed", compute='_compute_statistics')
    stat_open_rate = fields.Float("Opened (%)", compute='_compute_statistics')
    stat_click_rate = fields.Float("Clicked (%)", compute='_compute_statistics')
    is_ready = fields.Boolean("Complete", compute='_compute_is_ready')

    @api.depends('automation_id.audience_model')
    def _compute_audience_model_id(self):
        for step in self:
            step.audience_model_id = self.env['ir.model']._get(step.audience_model) if step.audience_model else False

    def _compute_statistics(self):
        runs = {}
        for step, state, count in self.env['advanced.marketing.run']._read_group(
                [('step_id', 'in', self.ids), ('participant_id.is_test', '=', False)],
                ['step_id', 'state'], ['__count']):
            runs[step.id, state] = count
        stats = self.env['advanced.marketing.trace']._statistics('mailing_id', self.mailing_id.ids)
        for step in self:
            values = stats.get(step.mailing_id.id, {})
            step.stat_done = runs.get((step.id, 'done'), 0)
            step.stat_waiting = runs.get((step.id, 'scheduled'), 0)
            step.stat_failed = runs.get((step.id, 'failed'), 0)
            step.stat_open_rate = values.get('open_rate', 0)
            step.stat_click_rate = values.get('click_rate', 0)

    def _compute_is_ready(self):
        for step in self:
            step.is_ready = not step._problems()

    def _problems(self):
        """What still has to be filled in before this step can run."""
        self.ensure_one()
        step = self.sudo()
        problems = []
        if step.step_type in MESSAGE_STEPS:
            problems = step.mailing_id._content_problems() if step.mailing_id else [_("It has no message.")]
        elif step.step_type == 'condition':
            try:
                step.automation_id._audience_search([('id', '=', 0)])
                step._matches(self.env[step.audience_model].browse() if step.audience_model else None)
            except (UserError, ValueError, KeyError, TypeError):
                problems.append(_("The condition is not valid."))
            if {'yes', 'no'}.isdisjoint(step.out_connection_ids.mapped('trigger_type')):
                problems.append(_("Connect a \"Yes\" or a \"No\" step to it."))
        elif step.step_type in ('add_to_list', 'remove_from_list') and not step.list_ids:
            problems.append(_("Choose a mailing list."))
        elif step.step_type == 'add_tag':
            if not step.tag_ids:
                problems.append(_("Choose a tag."))
            if step.audience_model != 'advanced.marketing.contact':
                problems.append(_("Tags can only be added to contacts on mailing lists."))
        elif step.step_type == 'create_activity':
            if not step.activity_summary and not step.activity_type_id:
                problems.append(_("Fill in the activity."))
            if step.audience_model and 'activity_ids' not in self.env[step.audience_model]._fields:
                problems.append(_("These recipients can't have activities."))
        elif step.step_type == 'server_action':
            if not step.server_action_id:
                problems.append(_("Choose a server action."))
            elif step.server_action_id.model_id.model != step.audience_model:
                problems.append(_("The server action is made for other records than the recipients."))
        elif step.step_type == 'run_workflow':
            if not step.workflow_id:
                problems.append(_("Choose a workflow."))
            elif step.workflow_id.model_id.model != step.audience_model:
                problems.append(_("The workflow is made for other records than the recipients."))
        return problems

    @api.model_create_multi
    def create(self, vals_list):
        automations = self.env['advanced.marketing.automation'].browse(
            {vals['automation_id'] for vals in vals_list if vals.get('automation_id')})
        automations._check_editable()
        self._check_admin_steps(vals_list)
        if not self.env.su:
            vals_list = [{k: v for k, v in vals.items() if k != 'mailing_id'} for vals in vals_list]
        steps = super().create(vals_list)
        steps._sync_mailing()
        return steps

    def write(self, vals):
        if vals.keys() - {'canvas_x', 'canvas_y'}:
            self.automation_id._check_editable()
        self._check_admin_steps([vals])
        if 'mailing_id' in vals and not self.env.su:
            raise AccessError(_("The message of a step is made automatically."))
        if 'automation_id' in vals and any(s.automation_id.id != vals['automation_id'] for s in self):
            raise UserError(_("A step can't move to another automation."))
        if 'step_type' in vals and any(s.step_type == 'start' and vals['step_type'] != 'start' for s in self):
            raise UserError(_("Every flow has a Start."))
        res = super().write(vals)
        if 'step_type' in vals or 'name' in vals:
            self._sync_mailing()
        return res

    def _check_admin_steps(self, vals_list):
        if self.env.su or self.env.user.has_group('advanced_marketing.group_am_admin'):
            return
        if any(vals.get('step_type') in ADMIN_STEPS for vals in vals_list):
            raise AccessError(_("Only Marketing Manager administrators can add steps that run server actions or "
                                "workflows."))

    def unlink(self):
        mailings = self.sudo().mailing_id
        res = super().unlink()
        # a step owns its message
        mailings.exists().unlink()
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_except_start(self):
        self.automation_id._check_editable()
        if any(s.step_type == 'start' for s in self) and not self.env.context.get('am_delete_automation'):
            raise UserError(_("The Start of a flow can't be deleted."))

    @api.constrains('step_type', 'automation_id')
    def _check_one_start(self):
        for automation in self.automation_id:
            if len(automation.step_ids.filtered(lambda s: s.step_type == 'start')) > 1:
                raise ValidationError(_("A flow has one Start."))

    def _sync_mailing(self):
        """Every message step owns one mailing, with the automation's audience and campaign."""
        for step in self.sudo():
            channel = MESSAGE_STEPS.get(step.step_type)
            if not channel:
                continue
            automation = step.automation_id
            vals = {
                'campaign_id': automation.campaign_id.id, 'company_id': automation.company_id.id,
                'responsible_person_id': automation.responsible_person_id.id,
                'audience_type': automation.audience_type, 'audience_model_id': automation.audience_model_id.id,
            }
            if step.mailing_id and step.mailing_id.channel == channel:
                step.mailing_id.write(vals)
            else:
                step.mailing_id = self.env['advanced.marketing.mailing'].sudo().create({
                    **vals, 'channel': channel, 'subject': step.name, 'automation_step_id': step.id})

    def copy(self, default=None):
        steps = super().copy(default)
        for old, new in zip(self, steps):
            if old.mailing_id and new.mailing_id:
                source = old.mailing_id.sudo()
                new.mailing_id.sudo().write({name: source[name] for name in (
                    'subject', 'preview_text', 'design', 'sms_body', 'sms_allow_unsubscribe', 'email_from', 'reply_to')})
                new.mailing_id.sudo().write({'card_id': source.card_id.id,
                                             'attachment_ids': [(6, 0, source.attachment_ids.ids)]})
        return steps

    def action_duplicate(self):
        """Used by the visual editor: copy without connections, slightly moved."""
        self.ensure_one()
        if self.step_type == 'start':
            raise UserError(_("A flow has one Start."))
        return self.copy({'name': _("%s (copy)", self.name), 'canvas_x': self.canvas_x + 40,
                          'canvas_y': self.canvas_y + 100}).id

    def action_open_message(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': self.name, 'res_model': 'advanced.marketing.mailing',
            'res_id': self.mailing_id.id, 'target': 'current',
            'views': [(self.env.ref('advanced_marketing.view_am_mailing_form').id, 'form')],
        }

    # ------------------------------------------------------------
    # Running
    # ------------------------------------------------------------

    def _matches(self, record):
        self.ensure_one()
        domain = safe_eval(self.condition_domain or '[]', {
            'uid': self.automation_id._audience_user().id, 'datetime': safe_datetime, 'time': safe_time,
            'context_today': lambda: fields.Date.context_today(self)})
        if record is None:
            return False
        # as the user who launched the automation, like the audience; raises for unknown fields
        return bool(record.with_context(active_test=False).search_count([('id', 'in', record.ids), *domain], limit=1))

    def _contact_of(self, participant, record):
        """The marketing contact behind a participant; made from its address for other records."""
        Contact = self.env['advanced.marketing.contact'].sudo()
        if record._name == Contact._name:
            return record.sudo()
        return Contact._find_or_create(self.automation_id._recipient_values(record), self.list_ids)

    def _run_action(self, participant, record):
        """Carry out a step that is not a message. Returns the outcome: 'yes'/'no' for conditions."""
        self.ensure_one()
        kind = self.step_type
        if kind == 'condition':
            return 'yes' if self._matches(record) else 'no'
        if kind == 'add_to_list':
            self.list_ids._subscribe(self._contact_of(participant, record))
        elif kind == 'remove_from_list':
            self.env['advanced.marketing.subscription'].search([
                ('list_id', 'in', self.list_ids.ids),
                ('contact_id', '=', self._contact_of(participant, record).id)]).write({'opt_out': True})
        elif kind == 'add_tag':
            record.sudo().write({'tag_ids': [(4, tag.id) for tag in self.tag_ids]})
        elif kind == 'create_activity':
            user = self.activity_user_id or self.automation_id.responsible_person_id or self.env.user
            record.sudo().activity_schedule(
                activity_type_id=self.activity_type_id.id or self.env.ref('mail.mail_activity_data_todo').id,
                summary=self.activity_summary, note=self.activity_note, user_id=user.id,
                date_deadline=fields.Date.context_today(self) + relativedelta(days=self.activity_days))
        elif kind == 'server_action':
            self.server_action_id.with_context(
                active_model=record._name, active_id=record.id, active_ids=record.ids).run()
        elif kind == 'run_workflow':
            self.workflow_id._execute_workflow_on_record(record.sudo(), 'manual')
        elif kind == 'stop':
            participant._leave('done')
        return False


class AdvancedMarketingStepConnection(models.Model):
    _name = 'advanced.marketing.step.connection'
    _description = 'Automation Connection'
    _order = 'sequence, id'

    automation_id = fields.Many2one(related='from_step_id.automation_id', store=True, index=True)
    from_step_id = fields.Many2one('advanced.marketing.step', string="From", required=True, ondelete='cascade', index=True)
    to_step_id = fields.Many2one('advanced.marketing.step', string="To", required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    label = fields.Char()
    from_step_type = fields.Selection(related='from_step_id.step_type', string="From Type")
    trigger_type = fields.Selection([
        ('always', "Always"),
        ('opened', "Opened the email"), ('not_opened', "Did not open the email"),
        ('clicked', "Clicked a link"), ('not_clicked', "Did not click"),
        ('replied', "Replied"), ('not_replied', "Did not reply"), ('bounced', "Could not be delivered"),
        ('yes', "Condition met"), ('no', "Condition not met"),
    ], string="Follow When", required=True, default='always')
    delay = fields.Integer("Wait", default=0)
    delay_unit = fields.Selection([
        ('minutes', "Minutes"), ('hours', "Hours"), ('days', "Days"), ('weeks', "Weeks"),
    ], default='days', required=True)

    _delay_positive = models.Constraint('CHECK (delay >= 0)', "The wait can't be negative.")
    _steps_uniq = models.Constraint('unique (from_step_id, to_step_id)', "These steps are already connected.")

    @api.constrains('from_step_id', 'to_step_id', 'trigger_type')
    def _check_steps(self):
        for connection in self:
            source, target = connection.from_step_id, connection.to_step_id
            if source.automation_id != target.automation_id or source == target:
                raise ValidationError(_("Connect two different steps of the same automation."))
            if target.step_type == 'start':
                raise ValidationError(_("Nothing can lead back to Start."))
            kind = connection.trigger_type
            if kind in ('yes', 'no') and source.step_type != 'condition':
                raise ValidationError(_("\"Condition met\" and \"Condition not met\" only follow a Condition step."))
            if kind in EVENT_TRIGGERS or kind in NEGATIVE_TRIGGERS:
                if source.step_type not in MESSAGE_STEPS:
                    raise ValidationError(_("Opens, clicks and replies only follow an email or SMS step."))
                if source.step_type == 'send_sms' and kind not in ('always', 'clicked', 'not_clicked', 'bounced'):
                    raise ValidationError(_("Text messages can't report being opened or replied to. "
                                            "Use clicks instead."))
                if kind in NEGATIVE_TRIGGERS and not connection.delay:
                    raise ValidationError(_("Set how long to wait before deciding that someone did not react."))

    @api.model_create_multi
    def create(self, vals_list):
        Step = self.env['advanced.marketing.step']
        for vals in vals_list:
            source = Step.browse(vals.get('from_step_id'))
            source.automation_id._check_editable()
            # a line drawn from a condition starts as its first free answer
            if source.step_type == 'condition' and vals.get('trigger_type', 'always') == 'always':
                vals['trigger_type'] = 'no' if 'yes' in source.out_connection_ids.mapped('trigger_type') else 'yes'
        return super().create(vals_list)

    def write(self, vals):
        self.automation_id._check_editable()
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_check_editable(self):
        self.automation_id._check_editable()

    def _due_date(self, participant):
        self.ensure_one()
        now = fields.Datetime.now()
        if participant.is_test:
            return now
        return now + relativedelta(**{self.delay_unit: self.delay})


class AdvancedMarketingParticipant(models.Model):
    _name = 'advanced.marketing.participant'
    _description = 'Automation Participant'
    _order = 'id desc'

    automation_id = fields.Many2one('advanced.marketing.automation', required=True, ondelete='cascade', index=True)
    name = fields.Char("Recipient")
    address = fields.Char("Email or Mobile", index=True)
    res_model = fields.Char("Recipient Model", required=True)
    res_id = fields.Many2oneReference("Recipient Record", model_field='res_model', required=True, index=True)
    is_test = fields.Boolean("Test")
    state = fields.Selection([
        ('running', "In Progress"), ('done', "Completed"), ('left', "Left the Audience"), ('stopped', "Stopped"),
    ], string="Status", default='running', required=True, index=True)
    run_ids = fields.One2many('advanced.marketing.run', 'participant_id', string="Steps")

    _recipient_uniq = models.UniqueIndex('(automation_id, res_id) WHERE is_test IS NOT TRUE')

    def _record(self):
        self.ensure_one()
        automation = self.automation_id
        if self.res_model not in self.env:
            return None
        if automation.audience_type == 'lists':
            return self.env[self.res_model].sudo().browse(self.res_id).exists() or None
        Model = automation._audience_env_model()
        return Model.browse(self.res_id).exists() or None if Model is not None else None

    def _begin(self):
        """Everyone passes Start at once; the waits on its connections apply."""
        Run = self.env['advanced.marketing.run']
        for automation, participants in self.grouped('automation_id').items():
            start = automation._start_step()
            Run.create([{'participant_id': p.id, 'step_id': start.id, 'state': 'done',
                         'executed_date': fields.Datetime.now()} for p in participants])._follow('always')

    def _leave(self, state):
        self.run_ids.filtered(lambda r: r.state == 'scheduled').write({'state': 'cancelled'})
        self.write({'state': state})

    def _update_done(self):
        for participant in self.filtered(lambda p: p.state == 'running'):
            if not participant.run_ids.filtered(lambda r: r.state == 'scheduled'):
                participant.state = 'done'

    def action_open_record(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': self.res_model, 'res_id': self.res_id,
                'views': [(False, 'form')]}


class AdvancedMarketingRun(models.Model):
    """One step for one participant."""
    _name = 'advanced.marketing.run'
    _description = 'Automation Step Run'
    _order = 'schedule_date desc, id desc'
    _rec_name = 'step_id'

    participant_id = fields.Many2one('advanced.marketing.participant', required=True, ondelete='cascade', index=True)
    automation_id = fields.Many2one(related='participant_id.automation_id', store=True, index=True)
    step_id = fields.Many2one('advanced.marketing.step', required=True, ondelete='cascade', index=True)
    connection_id = fields.Many2one('advanced.marketing.step.connection', string="Followed", ondelete='set null')
    previous_run_id = fields.Many2one('advanced.marketing.run', ondelete='set null')
    schedule_date = fields.Datetime("Planned For", default=fields.Datetime.now, index=True)
    executed_date = fields.Datetime("Done On")
    state = fields.Selection([
        ('scheduled', "Waiting"), ('done', "Done"), ('skipped', "Skipped"), ('cancelled', "Cancelled"),
        ('failed', "Failed"),
    ], string="Status", default='scheduled', required=True, index=True)
    error = fields.Char()
    trace_ids = fields.One2many('advanced.marketing.trace', 'run_id', string="Messages")

    _once_uniq = models.UniqueIndex("(participant_id, step_id) WHERE state IN ('scheduled', 'done', 'failed')")

    @api.model
    def _due(self, limit):
        return self.search([
            ('state', '=', 'scheduled'), ('schedule_date', '<=', fields.Datetime.now()),
            ('participant_id.state', '=', 'running'), ('participant_id.is_test', '=', False),
            ('automation_id.state', '=', 'running')], order='schedule_date, id', limit=limit)

    def _follow(self, outcome, connections=None):
        """Plan the next steps. `outcome` is what just happened: always, yes/no or a message event."""
        vals_list = []
        for run in self:
            wanted = {outcome} if outcome in EVENT_TRIGGERS else {outcome, 'always', *NEGATIVE_TRIGGERS}
            done = set(run.participant_id.run_ids.filtered(
                lambda r: r.state in ('scheduled', 'done', 'failed')).step_id.ids)
            for connection in run.step_id.out_connection_ids:
                target = connection.to_step_id
                # everyone passes a step once, whichever way they get there first
                if connection.trigger_type not in wanted or not target.active or target.id in done:
                    continue
                done.add(target.id)
                vals_list.append({
                    'participant_id': run.participant_id.id, 'step_id': target.id, 'connection_id': connection.id,
                    'previous_run_id': run.id, 'schedule_date': connection._due_date(run.participant_id)})
        return self.create(vals_list)

    def _on_message_event(self, event):
        """Someone opened, clicked, replied or bounced (called by advanced.marketing.trace)."""
        runs = self.sudo().filtered(
            lambda r: r.state == 'done' and r.participant_id.state in ('running', 'done')
            and (r.automation_id.state in ('running', 'paused') or r.participant_id.is_test))
        planned = runs._follow(event)
        if planned:
            planned.participant_id.write({'state': 'running'})
            tests = planned.filtered('participant_id.is_test')
            tests._execute()
            if planned - tests:
                cron = self.env.ref('advanced_marketing.ir_cron_am_automations').sudo()
                cron._trigger(at=min((planned - tests).mapped('schedule_date')))

    def _reacted(self):
        """Whether what this run waited for not to happen did happen."""
        self.ensure_one()
        date_field = NEGATIVE_TRIGGERS.get(self.connection_id.trigger_type)
        return bool(date_field and any(trace[date_field] for trace in self.previous_run_id.trace_ids))

    def _execute(self):
        """Carry out steps. A failure stops that participant's path, never the others."""
        todo = self.sudo().filtered(lambda r: r.state == 'scheduled')
        matching = {}
        for automation in todo.automation_id:
            if automation.exit_on_mismatch:
                matching[automation.id] = set(automation._audience_search().ids)
        for step, runs in todo.grouped('step_id').items():
            ready = self.browse()
            for run in runs:
                participant = run.participant_id
                if participant.state != 'running' or run.state != 'scheduled':
                    continue
                if run._reacted():
                    run.write({'state': 'skipped', 'executed_date': fields.Datetime.now()})
                elif participant._record() is None or (
                        not participant.is_test and participant.automation_id.id in matching
                        and participant.res_id not in matching[participant.automation_id.id]):
                    participant._leave('left')
                else:
                    ready |= run
            if step.step_type in MESSAGE_STEPS:
                ready._execute_message(step)
            else:
                for run in ready:
                    run._execute_action(step)
        todo.participant_id._update_done()

    def _execute_message(self, step):
        if not self:
            return
        now = fields.Datetime.now()
        mailing = step.mailing_id
        mailing.sender_user_id = step.automation_id._audience_user()
        Trace = self.env['advanced.marketing.trace']
        traces = Trace.browse()
        try:
            with self.env.cr.savepoint():
                for run in self:
                    values = mailing._recipient_values(run.participant_id._record())
                    traces |= Trace.create(mailing._trace_vals(
                        [values], run_id=run.id, is_test=run.participant_id.is_test))
                self.write({'state': 'done', 'executed_date': now})
                self._follow('always')
        except Exception as error:
            _logger.exception("Marketing automation step %s failed", step.id)
            self.write({'state': 'failed', 'executed_date': now, 'error': str(error)[:500]})
            return
        mailing._send_traces(traces, auto_commit=self.env.context.get('marketing_auto_commit', False))

    def _execute_action(self, step):
        self.ensure_one()
        now = fields.Datetime.now()
        try:
            with self.env.cr.savepoint():
                outcome = step._run_action(self.participant_id, self.participant_id._record())
                self.write({'state': 'done', 'executed_date': now})
                if step.step_type != 'stop':
                    self._follow(outcome or 'always')
        except Exception as error:
            _logger.info("Marketing automation step %s failed for participant %s", step.id, self.participant_id.id,
                         exc_info=True)
            self.write({'state': 'failed', 'executed_date': now, 'error': str(error)[:500]})
