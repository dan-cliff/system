from odoo import _, api, fields, models, tools
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain

MAX_TEST_ADDRESSES = 10


class AdvancedMarketingTest(models.TransientModel):
    _name = 'advanced.marketing.test'
    _description = 'Send a Test'

    mailing_id = fields.Many2one('advanced.marketing.mailing', required=True, ondelete='cascade')
    channel = fields.Selection(related='mailing_id.channel')
    engine_name = fields.Char(related='mailing_id.engine_name')
    addresses = fields.Text(
        "Send To", required=True, compute='_compute_addresses', store=True, readonly=False, precompute=True,
        help="One email address or mobile number per line.")

    @api.depends('mailing_id')
    def _compute_addresses(self):
        for wizard in self:
            user = self.env.user
            wizard.addresses = (user.email if wizard.mailing_id.channel == 'email' else user.partner_id.phone) or ''

    def action_send(self):
        self.ensure_one()
        mailing = self.mailing_id
        mailing.check_access('read')
        email = mailing.channel == 'email'
        addresses, wrong = [], []
        for line in (self.addresses or '').replace(',', '\n').splitlines():
            line = line.strip()
            if not line:
                continue
            address = tools.email_normalize(line) if email else self.env.user._phone_format(number=line)
            (addresses if address else wrong).append(address or line)
        if wrong:
            raise UserError(_("Check these addresses: %s", ', '.join(wrong)))
        if not addresses:
            raise UserError(_("Fill in who gets the test."))
        if len(addresses) > MAX_TEST_ADDRESSES:
            raise UserError(_("Send a test to at most %s addresses.", MAX_TEST_ADDRESSES))
        own = self.env.user.email_normalized if email else self.env.user.partner_id._phone_format()
        if not mailing._may_send() and set(addresses) != {own}:
            raise AccessError(_("Without the \"Mailings: Send\" permission you can only send tests to yourself."))
        problems = mailing._content_problems()
        if problems:
            raise UserError('\n'.join(problems))
        record = mailing._audience_search()[:1]
        sample = mailing._recipient_values(record) if record else {
            'res_model': False, 'res_id': False, 'name': self.env.user.name}
        traces = mailing.sudo()._send_to([
            {**sample, 'email': address if email else False, 'phone': False if email else address}
            for address in addresses], is_test=True)
        failed = traces.filtered(lambda t: t.state in ('failed', 'cancelled'))
        if failed:
            reasons = dict(traces._fields['reason']._description_selection(self.env))
            raise UserError(_("The test could not be sent:\n%s", '\n'.join(
                f'{t.email or t.phone}: {t.error or reasons.get(t.reason) or ""}' for t in failed)))
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'type': 'success', 'message': _("Test sent with %s.", mailing.engine_name),
                       'next': {'type': 'ir.actions.act_window_close'}},
        }


class AdvancedMarketingAddToList(models.TransientModel):
    _name = 'advanced.marketing.add.to.list'
    _description = 'Add Contacts to Mailing Lists'

    contact_ids = fields.Many2many('advanced.marketing.contact', required=True)
    list_ids = fields.Many2many('advanced.marketing.list', string="Mailing Lists")
    new_list_name = fields.Char("Or a New List")

    def action_add(self):
        self.ensure_one()
        lists = self.list_ids
        if self.new_list_name:
            lists |= self.env['advanced.marketing.list'].create({'name': self.new_list_name})
        if not lists:
            raise UserError(_("Choose a mailing list or fill in the name of a new one."))
        added = lists._subscribe(self.contact_ids)
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'type': 'success', 'message': _("%s subscriptions added.", len(added)),
                       'next': {'type': 'ir.actions.act_window_close'}},
        }


class AdvancedMarketingPasteContacts(models.TransientModel):
    _name = 'advanced.marketing.paste.contacts'
    _description = 'Paste Contacts'

    contacts_text = fields.Text(
        "Contacts", required=True, help="One contact per line: an email address, or \"Name\" <address>.")
    list_ids = fields.Many2many('advanced.marketing.list', string="Mailing Lists", required=True)

    def action_import(self):
        self.ensure_one()
        pairs = {}
        for name, email in tools.mail.email_split_tuples((self.contacts_text or '').replace('\n', ',').replace(';', ',')):
            normalized = tools.email_normalize(email)
            if normalized:
                pairs.setdefault(normalized, name or normalized)
        if not pairs:
            raise UserError(_("No email address was found in the text."))
        Contact = self.env['advanced.marketing.contact']
        company = self.list_ids[:1].company_id or self.env.company
        existing = Contact.search([('email_normalized', 'in', list(pairs)), ('company_id', '=', company.id)])
        known = set(existing.mapped('email_normalized'))
        created = Contact.create([{'name': name, 'email': email, 'company_id': company.id}
                                  for email, name in pairs.items() if email not in known])
        self.list_ids._subscribe(existing | created)
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'type': 'success', 'next': {'type': 'ir.actions.act_window_close'},
                       'message': _("%(new)s new contacts, %(known)s already known.", new=len(created),
                                    known=len(existing))},
        }


class AdvancedMarketingMergeLists(models.TransientModel):
    _name = 'advanced.marketing.merge.lists'
    _description = 'Merge Mailing Lists'

    source_ids = fields.Many2many('advanced.marketing.list', string="Lists to Merge", required=True,
                                  default=lambda self: self.env.context.get('active_ids'))
    target_id = fields.Many2one('advanced.marketing.list', string="Into", required=True)
    archive_sources = fields.Boolean("Archive the Merged Lists", default=True)

    def action_merge(self):
        self.ensure_one()
        sources = self.source_ids - self.target_id
        if not sources:
            raise UserError(_("Choose at least one other list to merge."))
        subscriptions = self.env['advanced.marketing.subscription'].search([
            ('list_id', 'in', sources.ids), ('opt_out', '=', False), ('contact_id.active', '=', True)])
        self.target_id._subscribe(subscriptions.contact_id)
        if self.archive_sources:
            sources.action_archive()
        return {'type': 'ir.actions.act_window', 'res_model': self.target_id._name, 'res_id': self.target_id.id,
                'views': [(False, 'form')]}


class AdvancedMarketingAutomationTest(models.TransientModel):
    _name = 'advanced.marketing.automation.test'
    _description = 'Test an Automation'

    automation_id = fields.Many2one('advanced.marketing.automation', required=True, ondelete='cascade')
    record_ref = fields.Reference(selection='_selection_models', string="Recipient", required=True,
                                  compute='_compute_record_ref', store=True, readonly=False, precompute=True)

    @api.model
    def _selection_models(self):
        models_found = self.env['ir.model'].sudo().search(
            Domain('model', '=', 'advanced.marketing.contact')
            | Domain(self.env['advanced.marketing.audience.mixin']._audience_model_domain()))
        return [(model.model, model.name) for model in models_found]

    @api.depends('automation_id')
    def _compute_record_ref(self):
        for wizard in self:
            record = wizard.automation_id._audience_search()[:1] if wizard.automation_id else False
            wizard.record_ref = f'{record._name},{record.id}' if record else False

    def action_run(self):
        """Really sends the messages and carries out the steps, without the waits."""
        self.ensure_one()
        automation = self.automation_id
        automation._check_may_launch()
        record = self.record_ref
        if not record or record._name != automation.audience_model:
            raise UserError(_("Choose a recipient of the kind this automation is for."))
        record.check_access('read')
        if not automation.sudo().sender_user_id:
            automation.sudo().sender_user_id = self.env.user
        automation._check_flow()
        automation = automation.sudo()
        old = automation.participant_ids.filtered(lambda p: p.is_test and p.res_id == record.id)
        old.unlink()
        values = automation._recipient_values(record)
        participant = self.env['advanced.marketing.participant'].sudo().create({
            'automation_id': automation.id, 'res_model': record._name, 'res_id': record.id, 'is_test': True,
            'name': values['name'], 'address': values['email'] or values['phone']})
        participant._begin()
        while runs := participant.run_ids.filtered(lambda r: r.state == 'scheduled'):
            runs._execute()
        return {
            'type': 'ir.actions.act_window', 'name': _("Test Result"), 'res_model': participant._name,
            'res_id': participant.id, 'views': [(False, 'form')],
        }


class AdvancedMarketingNewAutomation(models.TransientModel):
    _name = 'advanced.marketing.new.automation'
    _description = 'Start from a Ready-Made Flow'

    # technical: each flow is built by the method _flow_<key>
    flow = fields.Selection([
        ('blank', "Empty flow"),
        ('welcome', "Welcome: greet new contacts, follow up after 3 days"),
        ('follow_up', "Follow up: email, then a text to those who did not open it"),
        ('win_back', "Win back: last chance before leaving the list"),
    ], required=True, default='welcome')
    name = fields.Char(required=True, default=lambda self: _("New Automation"))
    list_ids = fields.Many2many('advanced.marketing.list', string="Mailing Lists")
    campaign_id = fields.Many2one('advanced.marketing.campaign', string="Campaign")

    def action_create(self):
        self.ensure_one()
        automation = self.env['advanced.marketing.automation'].create({
            'name': self.name, 'list_ids': [(6, 0, self.list_ids.ids)], 'campaign_id': self.campaign_id.id,
            'include_existing': self.flow != 'welcome'})
        getattr(self, f'_flow_{self.flow}')(automation)
        return automation.action_open_canvas()

    def _step(self, automation, kind, name, x, y, after=None, trigger='always', delay=0, unit='days', text=None,
              **vals):
        step = self.env['advanced.marketing.step'].create({
            'automation_id': automation.id, 'step_type': kind, 'name': name, 'canvas_x': x, 'canvas_y': y,
            'sequence': 10 + 10 * len(automation.step_ids), **vals})
        if text and kind == 'send_sms':
            step.sudo().mailing_id.sms_body = text
        elif text:
            design = self.env['advanced.marketing.design']._default_design()
            design['blocks'][0]['text'] = name
            design['blocks'][1]['html'] = f'<p>{_("Hi {{first_name|there}},")}</p><p>{text}</p>'
            del design['blocks'][2]
            step.sudo().mailing_id.write({'design': design, 'subject': name})
        self.env['advanced.marketing.step.connection'].create({
            'from_step_id': (after or automation._start_step()).id, 'to_step_id': step.id,
            'trigger_type': trigger, 'delay': delay, 'delay_unit': unit})
        return step

    def _flow_blank(self, automation):
        pass

    def _flow_welcome(self, automation):
        welcome = self._step(automation, 'send_email', _("Welcome!"), 360, 160,
                             text=_("Great to have you with us. Here is what you can expect."))
        self._step(automation, 'send_email', _("Did you know?"), 640, 80, welcome, 'opened', 3,
                   text=_("Some tips to get you started."))
        self._step(automation, 'send_email', _("We saved this for you"), 640, 260, welcome, 'not_opened', 3,
                   text=_("You may have missed our first email."))

    def _flow_follow_up(self, automation):
        first = self._step(automation, 'send_email', _("Our news"), 360, 160, text=_("Here is our news."))
        self._step(automation, 'send_sms', _("Text reminder"), 640, 80, first, 'not_opened', 2,
                   text=_("Hi {{first_name|there}}, we emailed you some news. Have a look!"))
        self._step(automation, 'create_activity', _("Call the contact"), 640, 260, first, 'clicked',
                   activity_summary=_("Call: clicked a link in our email"))

    def _flow_win_back(self, automation):
        first = self._step(automation, 'send_email', _("We miss you"), 360, 160,
                           text=_("It has been a while. Here is what is new."))
        last = self._step(automation, 'send_email', _("Shall we stay in touch?"), 640, 260, first, 'not_opened', 7,
                          text=_("If we don't hear from you we will stop writing."))
        self._step(automation, 'remove_from_list', _("Leave the list"), 920, 260, last, 'not_opened', 7,
                   list_ids=[(6, 0, automation.list_ids.ids)])
