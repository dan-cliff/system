from odoo import api, fields, models


class AdvancedMarketingCampaign(models.Model):
    _name = 'advanced.marketing.campaign'
    _description = 'Marketing Campaign'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_start desc, id desc'
    _org_form_company = True

    name = fields.Char(required=True, tracking=True)
    active = fields.Boolean(default=True)
    color = fields.Integer()
    company_id = fields.Many2one(
        'res.company', required=True, default=lambda self: self.env.company, index=True)
    responsible_person_id = fields.Many2one(
        'res.users', string="Responsible Person", default=lambda self: self.env.user,
        domain="[('share', '=', False)]", tracking=True, index=True)
    stage_id = fields.Many2one(
        'advanced.marketing.campaign.stage', string="Stage", tracking=True, copy=False,
        group_expand='_read_group_stage_ids', ondelete='restrict',
        default=lambda self: self.env['advanced.marketing.campaign.stage'].search([], limit=1))
    tag_ids = fields.Many2many('advanced.marketing.tag', string="Tags")
    date_start = fields.Date("Start Date", tracking=True)
    date_end = fields.Date("End Date", tracking=True)
    description = fields.Html("Brief", help="Goal, audience and key messages of the campaign.")
    # The tracking campaign other apps (CRM, Sales, Website) attribute their records to.
    utm_campaign_id = fields.Many2one(
        'utm.campaign', string="Tracking Campaign", ondelete='set null', copy=False, readonly=True)

    mailing_ids = fields.One2many('advanced.marketing.mailing', 'campaign_id', string="Mailings")
    automation_ids = fields.One2many('advanced.marketing.automation', 'campaign_id', string="Automations")
    card_ids = fields.One2many('advanced.marketing.card', 'campaign_id', string="Cards")
    link_ids = fields.One2many('advanced.marketing.link', 'campaign_id', string="Links")
    email_count = fields.Integer(compute='_compute_counts')
    sms_count = fields.Integer("SMS Count", compute='_compute_counts')
    automation_count = fields.Integer(compute='_compute_counts')
    card_count = fields.Integer(compute='_compute_counts')
    link_count = fields.Integer(compute='_compute_counts')
    sent_count = fields.Integer("Sent", compute='_compute_statistics')
    open_rate = fields.Float("Opened (%)", compute='_compute_statistics')
    click_rate = fields.Float("Clicked (%)", compute='_compute_statistics')

    @api.model
    def _read_group_stage_ids(self, stages, domain):
        return stages.search([])

    def _compute_counts(self):
        def count(model, domain=()):
            return dict(self.env[model]._read_group(
                [('campaign_id', 'in', self.ids), *domain], ['campaign_id'], ['__count']))
        emails = count('advanced.marketing.mailing', [('channel', '=', 'email'), ('automation_step_id', '=', False)])
        sms = count('advanced.marketing.mailing', [('channel', '=', 'sms'), ('automation_step_id', '=', False)])
        automations = count('advanced.marketing.automation')
        cards = count('advanced.marketing.card')
        links = count('advanced.marketing.link')
        for campaign in self:
            campaign.email_count = emails.get(campaign, 0)
            campaign.sms_count = sms.get(campaign, 0)
            campaign.automation_count = automations.get(campaign, 0)
            campaign.card_count = cards.get(campaign, 0)
            campaign.link_count = links.get(campaign, 0)

    def _compute_statistics(self):
        stats = self.env['advanced.marketing.trace']._statistics('campaign_id', self.ids)
        for campaign in self:
            values = stats.get(campaign.id, {})
            campaign.sent_count = values.get('sent', 0)
            campaign.open_rate = values.get('open_rate', 0)
            campaign.click_rate = values.get('click_rate', 0)

    def _utm_campaign(self):
        """The tracking campaign of this campaign, created the first time it is needed."""
        if not self:
            return self.env['utm.campaign']
        self.ensure_one()
        campaign = self.sudo()
        if not campaign.utm_campaign_id:
            campaign.utm_campaign_id = self.env['utm.campaign'].sudo().create({
                'title': campaign.name,
                'user_id': campaign.responsible_person_id.id or self.env.uid,
            })
        return campaign.utm_campaign_id

    def write(self, vals):
        res = super().write(vals)
        if vals.get('name'):
            self.sudo().utm_campaign_id.write({'title': vals['name']})
        return res

    def _action_open(self, xmlid, **context):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(xmlid)
        domain = [('campaign_id', '=', self.id)]
        if 'channel' in context:
            channel = context.pop('channel')
            domain += [('channel', '=', channel), ('automation_step_id', '=', False)]
            context['default_channel'] = channel
        action['domain'] = domain
        action['context'] = {'default_campaign_id': self.id, **context}
        return action

    def action_open_emails(self):
        return self._action_open('advanced_marketing.action_am_email', channel='email')

    def action_open_sms(self):
        return self._action_open('advanced_marketing.action_am_sms', channel='sms')

    def action_open_automations(self):
        return self._action_open('advanced_marketing.action_am_automation')

    def action_open_cards(self):
        return self._action_open('advanced_marketing.action_am_card')

    def action_open_links(self):
        return self._action_open('advanced_marketing.action_am_link')

    def action_open_traces(self):
        return self._action_open('advanced_marketing.action_am_trace')
