import json
import random
import re
from datetime import timedelta
from html import escape, unescape

from odoo import _, api, fields, models, tools
from odoo.exceptions import AccessError, UserError

from .audience_mixin import MERGE_TAG

BATCH_SIZE = 200
TRACE_BATCH = 1000
HREF = re.compile(r'(<a\b[^>]*?\bhref=")([^"]+)(")', re.I)
TEXT_URL = re.compile(r'https?://[^\s<>"{}]+[^\s<>"{}.,;:!?)]')
CONTENT_FIELDS = {
    'subject', 'preview_text', 'design', 'body_html', 'sms_body', 'email_from', 'reply_to', 'audience_type',
    'list_ids', 'audience_model_id', 'audience_domain', 'filter_id', 'attachment_ids', 'card_id',
    'sms_allow_unsubscribe', 'ab_test', 'ab_percent', 'company_id',
}
# Only the app's own code changes these: writing them directly would get round "Mailings: Send".
SENDING_FIELDS = {
    'state', 'sender_user_id', 'sent_date', 'ab_root_id', 'ab_winner', 'ab_decided', 'automation_step_id',
    'recipients_ready',
}


class AdvancedMarketingMailing(models.Model):
    _name = 'advanced.marketing.mailing'
    _description = 'Marketing Mailing'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'advanced.marketing.audience.mixin']
    _order = 'id desc'
    _rec_name = 'subject'
    _org_form_company = True

    channel = fields.Selection([('email', "Email"), ('sms', "SMS")], required=True, default='email', readonly=True)
    subject = fields.Char(required=True, tracking=True,
                          help="Subject of the email. For an SMS it is only an internal title.")
    active = fields.Boolean(default=True)
    color = fields.Integer()
    state = fields.Selection([
        ('draft', "Draft"), ('scheduled', "Scheduled"), ('sending', "Sending"), ('sent', "Sent"),
        ('cancelled', "Cancelled"),
    ], string="Status", default='draft', required=True, readonly=True, copy=False, tracking=True, index=True,
        group_expand=True)
    company_id = fields.Many2one(
        'res.company', required=True, default=lambda self: self.env.company, index=True,
        help="The company the mailing is from. It decides the SMS provider that is used.")
    responsible_person_id = fields.Many2one(
        'res.users', string="Responsible Person", default=lambda self: self.env.user,
        domain="[('share', '=', False)]", tracking=True, index=True)
    campaign_id = fields.Many2one('advanced.marketing.campaign', string="Campaign", ondelete='set null',
                                  index=True, tracking=True)
    tag_ids = fields.Many2many('advanced.marketing.tag', string="Tags")
    source_id = fields.Many2one('utm.source', string="Tracking Source", copy=False, readonly=True)

    # Email
    preview_text = fields.Char(help="Shown after the subject in most inboxes.")
    email_from = fields.Char("From", default=lambda self: self._default_email_from())
    reply_to = fields.Char(
        "Reply To", help="Where replies go. Leave empty to use the From address. Replies are only counted when "
                         "this address delivers to this database.")
    design = fields.Json(default=lambda self: self.env['advanced.marketing.design']._default_design(), copy=True)
    body_html = fields.Html("Rendered Email", compute='_compute_body_html', store=True, sanitize=False, readonly=True)
    attachment_ids = fields.Many2many('ir.attachment', string="Attachments")
    card_id = fields.Many2one('advanced.marketing.card', string="Card", ondelete='restrict', index='btree_not_null',
                              help="The personal card shown by the Card block.")

    # SMS
    sms_body = fields.Text("Message")
    sms_allow_unsubscribe = fields.Boolean("Add Unsubscribe Link", default=True)

    # Sending
    schedule_date = fields.Datetime("Send On", copy=False, tracking=True)
    sent_date = fields.Datetime("Sent On", readonly=True, copy=False)
    calendar_date = fields.Datetime("Date", compute='_compute_calendar_date', store=True)
    recipients_ready = fields.Boolean(readonly=True, copy=False)
    trace_ids = fields.One2many('advanced.marketing.trace', 'mailing_id', string="Messages Sent")
    link_ids = fields.One2many('advanced.marketing.link', 'mailing_id', string="Links")
    engine_name = fields.Char("Sent With", compute='_compute_engine_name')
    can_send = fields.Boolean(compute='_compute_can_send')

    # A/B test: variants share ab_root_id (the first version), which decides the settings
    ab_test = fields.Boolean("A/B Test")
    ab_percent = fields.Integer("Recipients per Version (%)", default=10)
    ab_criterion = fields.Selection([
        ('open_rate', "Most opened"), ('click_rate', "Most clicked"), ('reply_rate', "Most replies"),
        ('manual', "I choose the winner"),
    ], string="Winner", default='open_rate')
    ab_hours = fields.Integer("Choose the Winner After (Hours)", default=24)
    ab_root_id = fields.Many2one('advanced.marketing.mailing', string="A/B Test Of", readonly=True, copy=False,
                                 ondelete='cascade', index='btree_not_null')
    ab_variant_ids = fields.One2many('advanced.marketing.mailing', 'ab_root_id', string="Versions")
    ab_winner = fields.Boolean("Is the Winner", readonly=True, copy=False)
    ab_decided = fields.Boolean("A/B Test Finished", readonly=True, copy=False)

    # Automation: a mailing made for one of its steps is sent by the automation only
    automation_step_id = fields.Many2one('advanced.marketing.step', string="Automation Step", readonly=True,
                                         copy=False, ondelete='cascade', index='btree_not_null')
    automation_id = fields.Many2one(related='automation_step_id.automation_id', store=True, string="Automation")

    # Id in Odoo's Email / SMS Marketing, for mailings brought over from there
    legacy_id = fields.Integer(readonly=True, copy=False, index='btree_not_null')

    # Results
    recipient_count = fields.Integer("Number of Recipients", compute='_compute_statistics')
    sent_count = fields.Integer("Sent Messages", compute='_compute_statistics')
    opened_count = fields.Integer("Opened", compute='_compute_statistics')
    clicked_count = fields.Integer("Clicked", compute='_compute_statistics')
    waiting_count = fields.Integer("Waiting", compute='_compute_statistics')
    failed_count = fields.Integer("Failed", compute='_compute_statistics')
    skipped_count = fields.Integer("Not Sent", compute='_compute_statistics')
    delivery_rate = fields.Float("Delivered (%)", compute='_compute_statistics')
    open_rate = fields.Float("Opened (%)", compute='_compute_statistics')
    click_rate = fields.Float("Clicked (%)", compute='_compute_statistics')
    reply_rate = fields.Float("Replied (%)", compute='_compute_statistics')
    bounce_rate = fields.Float("Bounced (%)", compute='_compute_statistics')
    unsubscribe_rate = fields.Float("Unsubscribed (%)", compute='_compute_statistics')

    # ------------------------------------------------------------
    # Defaults and computes
    # ------------------------------------------------------------

    @api.model
    def _default_email_from(self):
        configured = self.env['ir.config_parameter'].sudo().get_param('advanced_marketing.email_from')
        return configured or self.env.company.email_formatted or self.env.user.email_formatted

    @api.depends('design', 'channel', 'company_id')
    def _compute_body_html(self):
        Design = self.env['advanced.marketing.design']
        for mailing in self:
            mailing.body_html = Design._render(mailing.design, mailing.company_id) \
                if mailing.channel == 'email' else False

    @api.depends('schedule_date', 'sent_date', 'state')
    def _compute_calendar_date(self):
        for mailing in self:
            mailing.calendar_date = mailing.sent_date or mailing.schedule_date or fields.Datetime.now()

    @api.depends_context('uid')
    def _compute_can_send(self):
        self.can_send = self._may_send()

    @api.model
    def _may_send(self):
        return self.env.su or self.env.user.has_group('advanced_marketing.group_am_mailing_send')

    @api.depends('channel', 'company_id')
    def _compute_engine_name(self):
        for mailing in self:
            mailing.engine_name = self._email_engine() if mailing.channel == 'email' \
                else self._sms_engine(mailing.company_id)

    @api.model
    def _email_engine(self):
        """Name of the email provider chosen in Settings. Only used to show it:
        the provider apps themselves take over ir.mail_server.send_email()."""
        param = self.env['ir.config_parameter'].sudo().get_param
        if 'postmark.api' in self.env and param('postmark_email.enabled'):
            return "Postmark"
        if 'mandrill.service' in self.env and self.env['mandrill.service'].sudo()._is_enabled():
            return "MailChimp"
        if 'twilio_notifications.enabled' in self._installed_senders() and param('twilio_notifications.enabled'):
            return "Twilio"
        return _("Outgoing Mail Server")

    @api.model
    def _installed_senders(self):
        fields_by_name = self.env['res.config.settings']._fields
        return {field.config_parameter for field in fields_by_name.values()
                if getattr(field, 'config_parameter', False)}

    @api.model
    def _sms_engine(self, company):
        company = (company or self.env.company).sudo()
        if 'sms_provider' in company._fields and company.sms_provider == 'twilio':
            return "Twilio"
        return "Odoo SMS"

    def _compute_statistics(self):
        Trace = self.env['advanced.marketing.trace']
        stats = Trace._statistics('mailing_id', self.ids)
        states = {}
        for mailing, state, count in Trace._read_group(
                [('mailing_id', 'in', self.ids), ('is_test', '=', False)], ['mailing_id', 'state'], ['__count']):
            states[mailing.id, state] = count
        for mailing in self:
            values = stats.get(mailing.id, {})
            mailing.recipient_count = values.get('total', 0)
            mailing.sent_count = values.get('sent', 0)
            mailing.opened_count = values.get('opened', 0)
            mailing.clicked_count = values.get('clicked', 0)
            mailing.waiting_count = states.get((mailing.id, 'outgoing'), 0) + states.get((mailing.id, 'processing'), 0)
            mailing.failed_count = states.get((mailing.id, 'failed'), 0)
            mailing.skipped_count = states.get((mailing.id, 'cancelled'), 0)
            for name in ('delivery_rate', 'open_rate', 'click_rate', 'reply_rate', 'bounce_rate', 'unsubscribe_rate'):
                mailing[name] = values.get(name, 0)

    # ------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            vals_list = [{k: v for k, v in vals.items() if k not in SENDING_FIELDS and k != 'body_html'}
                         for vals in vals_list]
        Design = self.env['advanced.marketing.design']
        return super().create([dict(vals, design=Design._clean(vals['design'])) if 'design' in vals else vals
                               for vals in vals_list])

    def write(self, vals):
        if not self.env.su:
            if SENDING_FIELDS & vals.keys() or 'body_html' in vals:
                raise AccessError(_("Use the Send, Schedule and Cancel buttons to change a mailing's status."))
            if CONTENT_FIELDS & vals.keys():
                if any(m.state != 'draft' for m in self):
                    raise UserError(_("Only drafts can be changed. Cancel the mailing first, or duplicate it."))
                if any(m.automation_id.state == 'running' for m in self) and not self.env.user.has_group(
                        'advanced_marketing.group_am_automation_launch'):
                    raise AccessError(_("This message belongs to a running automation. Ask someone who may "
                                        "launch automations to change it, or pause the automation first."))
            if 'schedule_date' in vals and any(m.state not in ('draft', 'scheduled') for m in self):
                raise UserError(_("This mailing is already being sent."))
            if 'schedule_date' in vals and any(m.state == 'scheduled' for m in self):
                self._check_may_send()
        if 'design' in vals:
            vals = dict(vals, design=self.env['advanced.marketing.design']._clean(vals['design']))
        return super().write(vals)

    def copy_data(self, default=None):
        default = default or {}
        return [dict(vals, subject=default.get('subject') or _("%s (copy)", mailing.subject))
                for mailing, vals in zip(self, super().copy_data(default))]

    @api.ondelete(at_uninstall=False)
    def _unlink_except_sending(self):
        if any(m.state == 'sending' for m in self):
            raise UserError(_("A mailing can't be deleted while it is being sent. Cancel it first."))

    # ------------------------------------------------------------
    # Buttons
    # ------------------------------------------------------------

    def _check_may_send(self):
        if not self._may_send():
            raise AccessError(_("You need the \"Mailings: Send\" permission to send or schedule mailings."))
        self.check_access('read')

    def _content_problems(self):
        """Why this message can't be sent yet."""
        self.ensure_one()
        problems = []
        if self.channel == 'email':
            if self.env['advanced.marketing.design']._is_empty(self.design):
                problems.append(_("The email is empty: add some content in the designer."))
            if not tools.email_normalize(self.email_from or '', strict=False):
                problems.append(_("Set a valid From address."))
            text = f'{self.subject} {self.preview_text or ""} {json.dumps(self.design or {})}'
            if self.env['advanced.marketing.design']._has_block(self.design, 'card') and not self.card_id:
                problems.append(_("The email has a Card block: choose the Card in the Settings tab."))
        else:
            if not (self.sms_body or '').strip():
                problems.append(_("Write the text message."))
            text = self.sms_body
        if self.card_id and self.card_id.res_model != self.audience_model:
            problems.append(_("The card \"%(card)s\" is made for other recipients than this mailing's.",
                              card=self.card_id.name))
        unknown = self._check_merge_tags(text)
        if unknown:
            problems.append(_("These merge tags don't exist on the recipients: %s",
                              ', '.join('{{%s}}' % tag for tag in unknown)))
        return problems

    def _check_ready(self):
        for mailing in self:
            problems = mailing._content_problems()
            if mailing.audience_type == 'lists' and not mailing.list_ids:
                problems.append(_("Choose at least one mailing list."))
            if mailing.audience_type == 'records' and not mailing.audience_model_id:
                problems.append(_("Choose the recipients."))
            if not problems and not mailing._audience_search():
                problems.append(_("Nobody matches the chosen audience."))
            if problems:
                raise UserError(_("\"%(name)s\" can't be sent yet:\n%(problems)s", name=mailing.subject,
                                  problems='\n'.join(f'- {problem}' for problem in problems)))

    def _launch(self, schedule_date=False):
        """Queue the mailings (and the other versions of an A/B test)."""
        self._check_may_send()
        mailings = self
        for mailing in self.filtered('ab_test'):
            root = mailing.ab_root_id or mailing
            versions = (root | root.ab_variant_ids).filtered(lambda m: m.state == 'draft' and m.active)
            versions.check_access('read')
            if len(root | root.ab_variant_ids) < 2:
                raise UserError(_("An A/B test needs at least two versions. Use \"Create Another Version\"."))
            if root.ab_percent < 1 or root.ab_percent * len(root | root.ab_variant_ids) > 100:
                raise UserError(_("The versions of an A/B test can't add up to more than 100% of the recipients."))
            mailings |= versions
        if any(m.automation_step_id for m in mailings):
            raise UserError(_("This message is sent by its automation."))
        if any(m.state != 'draft' for m in mailings):
            raise UserError(_("Only drafts can be sent."))
        # recipients are searched as the user who launches, never with more rights than they have
        mailings.sudo().write({'sender_user_id': self.env.user.id})
        mailings._check_ready()
        mailings.sudo().write({'state': 'scheduled', 'schedule_date': schedule_date})
        cron = self.env.ref('advanced_marketing.ir_cron_am_mailings').sudo()
        cron._trigger(at=schedule_date or None)

    def action_send(self):
        self._launch()

    def action_schedule(self):
        for mailing in self:
            if not mailing.schedule_date or mailing.schedule_date <= fields.Datetime.now():
                raise UserError(_("Fill in \"Send On\" with a date and time in the future first."))
            mailing._launch(mailing.schedule_date)

    def action_cancel(self):
        """Back to draft when nothing was sent yet, else stop the rest."""
        self._check_may_send()
        for mailing in self.sudo().filtered(lambda m: m.state in ('scheduled', 'sending')):
            if not mailing.recipients_ready:
                mailing.write({'state': 'draft', 'sender_user_id': False})
                continue
            mailing.trace_ids.filtered(lambda t: t.state == 'outgoing').write(
                {'state': 'cancelled', 'reason': 'cancelled'})
            mailing.write({'state': 'cancelled', 'sent_date': mailing.sent_date or fields.Datetime.now()})

    def action_retry_failed(self):
        self._check_may_send()
        for mailing in self.sudo().filtered(lambda m: m.state == 'sent'):
            failed = mailing.trace_ids.filtered(lambda t: t.state == 'failed')
            if failed:
                # the failed emails themselves would otherwise stay in the mail queue
                failed.mail_id.filtered(lambda m: m.state == 'exception').unlink()
                failed.write({'state': 'outgoing', 'error': False})
                mailing.state = 'sending'
        self.env.ref('advanced_marketing.ir_cron_am_mailings').sudo()._trigger()

    def action_test(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _("Send a Test"), 'target': 'new',
            'res_model': 'advanced.marketing.test', 'views': [(False, 'form')],
            'context': {'default_mailing_id': self.id},
        }

    def action_create_variant(self):
        self.ensure_one()
        self.check_access('write')
        root = self.ab_root_id or self
        if root.state != 'draft':
            raise UserError(_("Versions can only be added before the test is sent."))
        variant = root.copy({
            'subject': _("%(subject)s (version %(letter)s)", subject=root.subject,
                         letter=chr(ord('B') + len(root.ab_variant_ids) % 25)),
            'ab_test': True})
        variant.sudo().ab_root_id = root
        root.ab_test = True
        return {
            'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': variant.id,
            'views': [(False, 'form')],
        }

    def action_open_versions(self):
        self.ensure_one()
        root = self.ab_root_id or self
        action = self.env['ir.actions.act_window']._for_xml_id(
            'advanced_marketing.action_am_email' if self.channel == 'email' else 'advanced_marketing.action_am_sms')
        action['domain'] = ['|', ('id', '=', root.id), ('ab_root_id', '=', root.id)]
        action['context'] = {}
        return action

    def action_choose_winner(self):
        self.ensure_one()
        self._check_may_send()
        root = (self.ab_root_id or self).sudo()
        if not root.ab_test or root.ab_decided:
            raise UserError(_("This A/B test is already finished."))
        if any(m.state in ('scheduled', 'sending') for m in root | root.ab_variant_ids):
            raise UserError(_("Wait until every version has been sent."))
        return root._ab_send_winner(self.sudo())

    def action_save_template(self):
        self.ensure_one()
        if not self.env.user.has_group('advanced_marketing.group_am_admin'):
            raise AccessError(_("Only Marketing Manager administrators can add templates."))
        template = self.env['advanced.marketing.template'].create({
            'name': self.subject, 'subject': self.subject, 'preview_text': self.preview_text, 'design': self.design})
        return {
            'type': 'ir.actions.act_window', 'res_model': template._name, 'res_id': template.id,
            'views': [(False, 'form')],
        }

    def _action_open_traces(self, domain=(), name=None):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('advanced_marketing.action_am_trace')
        action['domain'] = [('mailing_id', '=', self.id), *domain]
        action['context'] = {}
        if name:
            action['name'] = name
        return action

    def action_open_traces(self):
        return self._action_open_traces()

    def action_open_opened(self):
        return self._action_open_traces([('open_date', '!=', False)], _("Opened"))

    def action_open_clicked(self):
        return self._action_open_traces([('click_date', '!=', False)], _("Clicked"))

    def action_open_bounced(self):
        return self._action_open_traces([('state', 'in', ('bounced', 'failed', 'cancelled'))], _("Not Delivered"))

    def action_open_links(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('advanced_marketing.action_am_link')
        action['domain'] = [('mailing_id', '=', self.id)]
        action['context'] = {}
        return action

    # ------------------------------------------------------------
    # Recipients
    # ------------------------------------------------------------

    def _blocked_addresses(self, values_list):
        key = 'email' if self.channel == 'email' else 'phone'
        addresses = list({values[key] for values in values_list if values[key]})
        if key == 'email':
            return set(self.env['mail.blacklist'].sudo().search([('email', 'in', addresses)]).mapped('email'))
        return set(self.env['phone.blacklist'].sudo().search([('number', 'in', addresses)]).mapped('number'))

    def _trace_vals(self, values_list, seen=None, **extra):
        """Trace values for recipients, with the ones that must not be written
        to marked as not sent: blocked, no address, or an address already used."""
        self.ensure_one()
        seen = set() if seen is None else seen
        key = 'email' if self.channel == 'email' else 'phone'
        blocked = self._blocked_addresses(values_list)
        result = []
        for values in values_list:
            address = values[key]
            reason = False
            if not address:
                reason = 'missing'
            elif address in blocked:
                reason = 'blacklisted'
            elif address in seen:
                reason = 'duplicate'
            else:
                seen.add(address)
            result.append({
                'mailing_id': self.id, 'res_model': values['res_model'], 'res_id': values['res_id'],
                'recipient_name': values['name'], 'email': values['email'], 'phone': values['phone'],
                'state': 'cancelled' if reason else 'outgoing', 'reason': reason, **extra})
        return result

    def _prepare_recipients(self):
        """List everyone the mailing goes to, once, when it starts."""
        self.ensure_one()
        records = self._audience_search()
        if self.ab_test and not self.ab_winner:
            root = self.ab_root_id or self
            records = root._ab_sample(records, self)
        elif self.ab_winner:
            root = self.ab_root_id
            done = self.env['advanced.marketing.trace'].search([
                ('mailing_id', 'in', (root | root.ab_variant_ids - self).ids), ('is_test', '=', False)])
            tested = set(done.mapped('res_id'))
            records = records.filtered(lambda r: r.id not in tested)
        seen = set()
        if self.legacy_id:
            # sending began in Odoo's own app
            sent = self.env['advanced.marketing.trace'].search([
                ('mailing_id', '=', self.id), ('is_test', '=', False), ('sent_date', '!=', False)])
            seen = set(sent.mapped('email' if self.channel == 'email' else 'phone'))
        if self.ab_winner:
            key = 'email' if self.channel == 'email' else 'phone'
            seen = set(done.filtered('sent_date').mapped(key))
        for ids in tools.split_every(TRACE_BATCH, records.ids):
            values_list = [self._recipient_values(record) for record in records.browse(ids)]
            self.env['advanced.marketing.trace'].create(self._trace_vals(values_list, seen))
        self.write({'recipients_ready': True, 'state': 'sending'})

    def _ab_sample(self, records, mailing):
        """This version's share of the recipients. Every version shuffles them the
        same way, so the shares never overlap."""
        versions = (self | self.ab_variant_ids).sorted('id')
        ids = sorted(records.ids)
        random.Random(f'am-ab-{self.id}').shuffle(ids)
        size = max(1, len(ids) * self.ab_percent // 100)
        position = versions.ids.index(mailing.id)
        return records.browse(ids[position * size:(position + 1) * size])

    # ------------------------------------------------------------
    # Sending
    # ------------------------------------------------------------

    def _prepare_source(self):
        """UTM source, so orders and leads from this mailing can be traced back."""
        self.ensure_one()
        if not self.source_id:
            name = self.subject or self.env._("Marketing")
            self.source_id = self.env['utm.source'].create({'name': f'{name} #{self.id}'})
        return self.source_id

    def _utm_medium(self):
        self.ensure_one()
        name = 'Email' if self.channel == 'email' else 'SMS'
        return self.env['utm.mixin'].sudo()._find_or_create_record('utm.medium', name)

    def _track_url(self, url, label=''):
        """The tracked link of this mailing for a URL, created once."""
        self.ensure_one()
        url = unescape(url)
        if not url.startswith(('http://', 'https://')) or MERGE_TAG.search(url):
            return None
        link = self.link_ids.filtered(lambda l: l.url == url)[:1]
        return link or self.env['advanced.marketing.link'].create({
            'url': url, 'name': label or url, 'mailing_id': self.id, 'campaign_id': self.campaign_id.id,
            'company_id': self.company_id.id, 'responsible_person_id': self.responsible_person_id.id,
            'source_id': self._prepare_source().id, 'medium_id': self._utm_medium().id,
        })

    def _tracked_body(self):
        """Email or SMS content with its links replaced by tracked ones. The
        recipient's token is added to each of them as {{link_token}}."""
        self.ensure_one()
        base_url = self.get_base_url()

        def track(url):
            link = self._track_url(url)
            return f'{base_url}/l/{link.code}/{{{{link_token}}}}' if link else None

        if self.channel == 'sms':
            return TEXT_URL.sub(lambda m: track(m.group(0)) or m.group(0), self.sms_body or '')
        body = str(self.body_html or '')
        body = re.sub(r'((?:src|href)=")(/web/)', lambda m: f'{m.group(1)}{base_url}{m.group(2)}', body)
        # some clients encode the braces of a merge tag used as an address
        body = body.replace('%7B%7B', '{{').replace('%7D%7D', '}}')
        return HREF.sub(lambda m: f'{m.group(1)}{track(m.group(2)) or m.group(2)}{m.group(3)}', body)

    def _recipient_urls(self, trace):
        base_url = self.get_base_url()
        urls = {
            'link_token': trace.token,
            'unsubscribe_url': f'{base_url}/marketing/preferences/{trace.token}',
            'view_url': f'{base_url}/marketing/view/{trace.token}',
        }
        if self.card_id:
            share = self.card_id.sudo()._share_for(trace.res_model, trace.res_id)
            urls.update(card_url=share.page_url, card_image_url=share.image_url)
        return urls

    def _render_for(self, trace, text, as_html=True):
        """Content for one recipient."""
        urls = self._recipient_urls(trace)
        for key in ('link_token', 'card_url', 'card_image_url'):
            value = urls.get(key, '')
            text = text.replace('{{%s}}' % key, escape(value) if as_html else value)
        recipient = {'res_model': trace.res_model, 'res_id': trace.res_id, 'name': trace.recipient_name,
                     'email': trace.email, 'phone': trace.phone}
        return self._render_merge_tags(text, recipient, urls, escape=escape if as_html else None)

    def _email_document(self, trace, body, track_opens=True):
        content = self._render_for(trace, body)
        if track_opens:
            content += (f'<img src="{self.get_base_url()}/marketing/t/{trace.token}/open.gif" '
                        f'width="1" height="1" alt="" style="display:block;"/>')
        preview = self._render_for(trace, self.preview_text or '', as_html=False)
        return self.env['advanced.marketing.design']._document(content, preview)

    def _send_traces(self, traces, auto_commit=False):
        """Hand messages to the email or SMS engine chosen in Settings."""
        self.ensure_one()
        # Twilio or Odoo is chosen per company, and automatic jobs run in the
        # administrator's company: always send from the mailing's own company.
        mailing = self.sudo().with_company(self.company_id).with_context(
            allowed_company_ids=self.company_id.ids, lang=self.env.user.lang or None)
        traces = traces.sudo().with_env(mailing.env).filtered(lambda t: t.state == 'outgoing')
        if traces:
            body = mailing._tracked_body()
            if mailing.channel == 'email':
                mailing._send_emails(traces, body, auto_commit)
            else:
                mailing._send_sms(traces, body, auto_commit)

    def _send_emails(self, traces, body, auto_commit):
        vals_list = []
        for trace in traces:
            unsubscribe = f'{self.get_base_url()}/marketing/unsubscribe/{trace.token}'
            vals_list.append({
                'subject': self._render_for(trace, self.subject, as_html=False),
                'body_html': self._email_document(trace, body),
                'email_from': self.email_from,
                'reply_to': self.reply_to or self.email_from,
                'email_to': tools.formataddr((trace.recipient_name or '', trace.email)),
                'attachment_ids': [(6, 0, self.attachment_ids.ids)],
                'auto_delete': True,
                'is_marketing': True,
                'state': 'outgoing',
                'headers': repr({
                    'List-Unsubscribe': f'<{unsubscribe}>',
                    'List-Unsubscribe-Post': 'List-Unsubscribe=One-Click',
                    'Precedence': 'list',
                    'X-Auto-Response-Suppress': 'OOF',
                }),
            })
        mails = self.env['mail.mail'].sudo().create(vals_list)
        for trace, mail in zip(traces, mails):
            trace.write({'mail_id': mail.id, 'message_id': mail.message_id, 'state': 'processing'})
        if auto_commit:
            # from here on the mail queue finishes the job, even if this process stops
            self.env.cr.commit()
        mails.send(auto_commit=auto_commit)

    def _send_sms(self, traces, body, auto_commit):
        Sms = self.env['sms.sms'].sudo()
        vals_list = []
        for trace in traces:
            text = self._render_for(trace, body, as_html=False)
            if self.sms_allow_unsubscribe and not trace.is_test:
                text = f'{text}\n' + _("Unsubscribe: %s", f'{self.get_base_url()}/marketing/preferences/{trace.token}')
            vals_list.append({'number': trace.phone, 'body': text, 'state': 'outgoing'})
        messages = Sms.create(vals_list)
        for trace, sms in zip(traces, messages):
            trace.write({'sms_uuid': sms.uuid, 'state': 'processing'})
        self.env['sms.tracker'].sudo().create([
            {'sms_uuid': sms.uuid, 'marketing_trace_id': trace.id} for trace, sms in zip(traces, messages)])
        if auto_commit:
            self.env.cr.commit()
        if not self.env['ir.mail_server']._disable_send() or self.env.context.get('marketing_force_sms'):
            messages.send(unlink_failed=True, unlink_sent=True)

    def _send_to(self, values_list, **trace_vals):
        """Send this message now to some recipients (automations and tests)."""
        self.ensure_one()
        Trace = self.env['advanced.marketing.trace'].sudo()
        traces = Trace.create(self._trace_vals(values_list, **trace_vals))
        self._send_traces(traces)
        return traces

    @api.model
    def _cron_send_mailings(self):
        """Send what is due, a batch at a time, oldest first."""
        Cron = self.env['ir.cron']
        now = fields.Datetime.now()
        mailings = self.search([
            ('state', 'in', ('scheduled', 'sending')), ('automation_step_id', '=', False),
            '|', ('schedule_date', '=', False), ('schedule_date', '<=', now)], order='schedule_date, id')
        Trace = self.env['advanced.marketing.trace']
        for mailing in mailings:
            if not mailing.try_lock_for_update(allow_referencing=True):
                continue
            if not mailing.recipients_ready:
                mailing._prepare_recipients()
                Cron._commit_progress()
            domain = [('mailing_id', '=', mailing.id), ('state', '=', 'outgoing'), ('is_test', '=', False)]
            while mailing.state == 'sending' and (traces := Trace.search(domain, limit=BATCH_SIZE, order='id')):
                mailing._send_traces(traces, auto_commit=not tools.config['test_enable'])
                if not Cron._commit_progress(len(traces), remaining=Trace.search_count(domain)):
                    self.env.ref('advanced_marketing.ir_cron_am_mailings')._trigger()
                    return
                mailing.invalidate_recordset(['state'])
            if mailing.state == 'sending':
                mailing.write({'state': 'sent', 'sent_date': fields.Datetime.now()})
                Cron._commit_progress()
        self._ab_choose_winners()

    # ------------------------------------------------------------
    # A/B tests
    # ------------------------------------------------------------

    @api.model
    def _ab_choose_winners(self):
        roots = self.search([
            ('ab_test', '=', True), ('ab_root_id', '=', False), ('ab_decided', '=', False),
            ('ab_criterion', '!=', 'manual'), ('state', '=', 'sent')])
        for root in roots:
            versions = root | root.ab_variant_ids.filtered(lambda m: m.state != 'draft')
            if any(m.state != 'sent' for m in versions):
                continue
            if max(versions.mapped('sent_date')) + timedelta(hours=max(root.ab_hours, 0)) > fields.Datetime.now():
                continue
            # a text message can't report being opened
            criterion = 'click_rate' if root.channel == 'sms' and root.ab_criterion == 'open_rate' \
                else root.ab_criterion
            root._ab_send_winner(max(versions, key=lambda m: (m[criterion], m.click_rate, -m.id)))

    def _ab_send_winner(self, version):
        """Send the winning version to everyone who was not part of the test."""
        self.ensure_one()
        winner = version.copy({'subject': version.subject})
        winner.write({
            'ab_root_id': self.id, 'ab_test': True, 'ab_winner': True, 'state': 'scheduled',
            'sender_user_id': version.sender_user_id.id})
        (self | self.ab_variant_ids).write({'ab_decided': True})
        self.env.ref('advanced_marketing.ir_cron_am_mailings').sudo()._trigger()
        return {
            'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': winner.id,
            'views': [(False, 'form')],
        }

    # ------------------------------------------------------------
    # Unsubscribing
    # ------------------------------------------------------------

    def _unsubscribe(self, trace, reason=None, feedback=False):
        """Take a recipient off the lists this mailing went to, or block the
        address when it did not go to a list."""
        self.ensure_one()
        lists = self.audience_type == 'lists' and (self.list_ids or self.automation_id.list_ids)
        contact = self.env['advanced.marketing.contact'].sudo().browse(
            trace.res_id if trace.res_model == 'advanced.marketing.contact' else []).exists()
        subscriptions = self.env['advanced.marketing.subscription'].sudo()
        if lists and contact:
            # every contact with this address, or the next mailing would still reach them
            domain = [('list_id', 'in', lists.ids), ('opt_out', '=', False)]
            address = [('contact_id', '=', contact.id)]
            if trace.channel == 'email' and trace.email:
                address = [('contact_id.email_normalized', '=', trace.email)]
            elif trace.phone:
                address = [('contact_id.phone_sanitized', '=', trace.phone)]
            subscriptions = subscriptions.search(domain + address)
            subscriptions.write({'opt_out': True, 'reason_id': reason.id if reason else False, 'feedback': feedback})
        else:
            self._block_address(trace)
        trace._mark('unsubscribed')
        return subscriptions

    @api.model
    def _block_address(self, trace):
        if trace.channel == 'email' and trace.email:
            self.env['mail.blacklist'].sudo()._add(trace.email, message=_("Unsubscribed from all marketing emails."))
        elif trace.phone:
            self.env['phone.blacklist'].sudo()._add([trace.phone], message=_("Unsubscribed from all marketing texts."))
