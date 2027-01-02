from odoo import _, api, fields, models, tools


class AdvancedMarketingList(models.Model):
    _name = 'advanced.marketing.list'
    _description = 'Mailing List'
    _inherit = ['mail.thread']
    _order = 'name, id'
    _org_form_company = True

    name = fields.Char(required=True, tracking=True)
    active = fields.Boolean(default=True)
    color = fields.Integer()
    description = fields.Text(
        "Public Description", help="Shown to contacts on the page where they manage their subscriptions.")
    is_public = fields.Boolean(
        "Show in Preferences", default=False,
        help="Contacts can see this list, and join or leave it, from the preferences link in every email.")
    legacy_id = fields.Integer(readonly=True, copy=False, index='btree_not_null')
    company_id = fields.Many2one(
        'res.company', required=True, default=lambda self: self.env.company, index=True)
    responsible_person_id = fields.Many2one(
        'res.users', string="Responsible Person", default=lambda self: self.env.user,
        domain="[('share', '=', False)]", index=True)
    subscription_ids = fields.One2many('advanced.marketing.subscription', 'list_id', string="Subscriptions")
    contact_count = fields.Integer("Contacts", compute='_compute_counts')
    email_count = fields.Integer("Can Receive Email", compute='_compute_counts')
    sms_count = fields.Integer("Can Receive SMS", compute='_compute_counts')
    optout_count = fields.Integer("Unsubscribed", compute='_compute_counts')

    def _compute_counts(self):
        rows = {}
        if self.ids:
            self.env['advanced.marketing.subscription'].flush_model()
            self.env['advanced.marketing.contact'].flush_model()
            self.env['mail.blacklist'].flush_model()
            self.env['phone.blacklist'].flush_model()
            self.env.cr.execute("""
                SELECT s.list_id,
                       COUNT(*) FILTER (WHERE NOT COALESCE(s.opt_out, FALSE)),
                       COUNT(*) FILTER (WHERE NOT COALESCE(s.opt_out, FALSE)
                                          AND c.email_normalized IS NOT NULL AND mb.id IS NULL),
                       COUNT(*) FILTER (WHERE NOT COALESCE(s.opt_out, FALSE)
                                          AND c.phone_sanitized IS NOT NULL AND pb.id IS NULL),
                       COUNT(*) FILTER (WHERE s.opt_out)
                  FROM advanced_marketing_subscription s
                  JOIN advanced_marketing_contact c ON c.id = s.contact_id AND c.active
             LEFT JOIN mail_blacklist mb ON mb.email = c.email_normalized AND mb.active
             LEFT JOIN phone_blacklist pb ON pb.number = c.phone_sanitized AND pb.active
                 WHERE s.list_id = ANY(%s)
              GROUP BY s.list_id""", [self.ids])
            rows = {row[0]: row[1:] for row in self.env.cr.fetchall()}
        for record in self:
            (record.contact_count, record.email_count,
             record.sms_count, record.optout_count) = rows.get(record.id, (0, 0, 0, 0))

    def copy_data(self, default=None):
        return [dict(vals, name=_("%s (copy)", record.name))
                for record, vals in zip(self, super().copy_data(default))]

    def action_open_contacts(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('advanced_marketing.action_am_contact')
        action['domain'] = [('list_ids', 'in', self.ids)]
        action['context'] = {'default_list_ids': [(6, 0, self.ids)]}
        return action

    def action_send_email(self):
        return self._action_new_mailing('email')

    def action_send_sms(self):
        return self._action_new_mailing('sms')

    def _action_new_mailing(self, channel):
        return {
            'type': 'ir.actions.act_window',
            'name': _("New Email") if channel == 'email' else _("New SMS"),
            'res_model': 'advanced.marketing.mailing',
            'views': [(False, 'form')],
            'context': {'default_channel': channel, 'default_audience_type': 'lists',
                        'default_list_ids': [(6, 0, self.ids)]},
        }

    def _subscribe(self, contacts):
        """Put contacts on these lists. Someone who unsubscribed stays unsubscribed."""
        Subscription = self.env['advanced.marketing.subscription']
        existing = {(s.list_id.id, s.contact_id.id) for s in Subscription.search([
            ('list_id', 'in', self.ids), ('contact_id', 'in', contacts.ids)])}
        return Subscription.create([
            {'list_id': mailing_list.id, 'contact_id': contact.id}
            for mailing_list in self for contact in contacts
            if (mailing_list.id, contact.id) not in existing])


class AdvancedMarketingContact(models.Model):
    _name = 'advanced.marketing.contact'
    _description = 'Marketing Contact'
    _inherit = ['mail.thread.blacklist', 'mail.thread.phone', 'mail.activity.mixin']
    _order = 'name, id'
    _org_form_company = True

    name = fields.Char(required=True, tracking=True)
    active = fields.Boolean(default=True)
    company_name = fields.Char("Organisation Name", tracking=True)
    email = fields.Char(tracking=True)
    phone = fields.Char("Mobile", tracking=True)
    country_id = fields.Many2one('res.country', string="Country")
    tag_ids = fields.Many2many('advanced.marketing.tag', string="Tags")
    legacy_id = fields.Integer(readonly=True, copy=False, index='btree_not_null')
    company_id = fields.Many2one(
        'res.company', required=True, default=lambda self: self.env.company, index=True)
    responsible_person_id = fields.Many2one(
        'res.users', string="Responsible Person", default=lambda self: self.env.user,
        domain="[('share', '=', False)]", index=True)
    subscription_ids = fields.One2many('advanced.marketing.subscription', 'contact_id', string="Subscriptions")
    list_ids = fields.Many2many(
        'advanced.marketing.list', string="Mailing Lists", compute='_compute_list_ids',
        inverse='_inverse_list_ids', search='_search_list_ids')
    trace_count = fields.Integer("Marketing Messages", compute='_compute_trace_count')

    @api.depends('subscription_ids.list_id', 'subscription_ids.opt_out')
    def _compute_list_ids(self):
        for contact in self:
            contact.list_ids = contact.subscription_ids.filtered(lambda s: not s.opt_out).list_id

    def _inverse_list_ids(self):
        Subscription = self.env['advanced.marketing.subscription']
        for contact in self:
            wanted = contact.list_ids
            subscriptions = Subscription.search([('contact_id', '=', contact.id)])
            subscriptions.filtered(lambda s: s.list_id not in wanted and not s.opt_out).unlink()
            subscriptions.filtered(lambda s: s.opt_out and s.list_id in wanted).write({'opt_out': False})
            Subscription.create([{'contact_id': contact.id, 'list_id': mailing_list.id}
                                 for mailing_list in wanted - subscriptions.list_id])

    def _search_list_ids(self, operator, value):
        if operator not in ('in', 'any', 'not in', 'not any'):
            return NotImplemented
        positive = 'in' if operator in ('in', 'not in') else 'any'
        domain = [('subscription_ids', 'any', [('list_id', positive, value), ('opt_out', '=', False)])]
        return domain if operator in ('in', 'any') else ['!', *domain]

    def _compute_trace_count(self):
        counts = dict(self.env['advanced.marketing.trace'].sudo()._read_group(
            [('res_model', '=', self._name), ('res_id', 'in', self.ids)], ['res_id'], ['__count']))
        for contact in self:
            contact.trace_count = counts.get(contact.id, 0)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name'):
                vals['name'] = vals.get('email') or vals.get('phone') or _("Unnamed Contact")
        return super().create(vals_list)

    @api.model
    def _find_or_create(self, values, lists):
        """The contact with this email (or phone) in the lists' company, created if new."""
        company = lists[:1].company_id or self.env.company
        email = tools.email_normalize(values.get('email') or '', strict=False)
        contact = self.browse()
        if email:
            contact = self.search([('email_normalized', '=', email), ('company_id', '=', company.id)], limit=1)
        elif values.get('phone'):
            contact = self.search(
                [('phone_sanitized', '=', values['phone']), ('company_id', '=', company.id)], limit=1)
        return contact or self.create({
            'name': values.get('name'), 'email': values.get('email'), 'phone': values.get('phone'),
            'company_id': company.id})

    def action_open_traces(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('advanced_marketing.action_am_trace')
        action['domain'] = [('res_model', '=', self._name), ('res_id', '=', self.id)]
        return action

    def action_blacklist_email(self):
        for email in set(self.mapped('email_normalized')) - {False}:
            self.env['mail.blacklist'].sudo()._add(email)

    def action_unblacklist_email(self):
        for email in set(self.mapped('email_normalized')) - {False}:
            self.env['mail.blacklist'].sudo()._remove(email)

    def action_add_to_list(self):
        return {
            'type': 'ir.actions.act_window',
            'name': _("Add to Mailing List"),
            'res_model': 'advanced.marketing.add.to.list',
            'views': [(False, 'form')],
            'target': 'new',
            'context': {'default_contact_ids': [(6, 0, self.ids)]},
        }


class AdvancedMarketingSubscription(models.Model):
    _name = 'advanced.marketing.subscription'
    _description = 'Mailing List Subscription'
    _order = 'list_id, id'
    _rec_name = 'list_id'

    contact_id = fields.Many2one('advanced.marketing.contact', required=True, ondelete='cascade', index=True)
    list_id = fields.Many2one('advanced.marketing.list', string="Mailing List", required=True,
                              ondelete='cascade', index=True)
    opt_out = fields.Boolean("Unsubscribed")
    opt_out_date = fields.Datetime(
        "Unsubscribed On", compute='_compute_opt_out_date', store=True, readonly=False)
    reason_id = fields.Many2one('advanced.marketing.optout.reason', string="Reason")
    feedback = fields.Text()

    _contact_list_uniq = models.Constraint(
        'unique (contact_id, list_id)', "This contact is already on that mailing list.")

    @api.depends('opt_out')
    def _compute_opt_out_date(self):
        for subscription in self:
            subscription.opt_out_date = (subscription.opt_out_date or fields.Datetime.now()) \
                if subscription.opt_out else False
