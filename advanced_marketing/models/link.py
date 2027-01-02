import secrets
import string
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

CODE_ALPHABET = string.ascii_letters + string.digits
CODE_LENGTH = 6


class AdvancedMarketingLink(models.Model):
    _name = 'advanced.marketing.link'
    _description = 'Tracked Link'
    _order = 'id desc'
    _org_form_company = True

    name = fields.Char("Title", required=True)
    active = fields.Boolean(default=True)
    url = fields.Char("Target URL", required=True)
    code = fields.Char("Short Code", required=True, copy=False, index=True,
                       default=lambda self: self._new_code())
    short_url = fields.Char("Short Link", compute='_compute_short_url')
    button_label = fields.Char("Link Text")
    legacy_id = fields.Integer(readonly=True, copy=False, index='btree_not_null')
    company_id = fields.Many2one(
        'res.company', required=True, default=lambda self: self.env.company, index=True)
    responsible_person_id = fields.Many2one(
        'res.users', string="Responsible Person", default=lambda self: self.env.user,
        domain="[('share', '=', False)]", index=True)
    campaign_id = fields.Many2one('advanced.marketing.campaign', string="Campaign", ondelete='set null', index=True)
    medium_id = fields.Many2one('utm.medium', string="Medium")
    source_id = fields.Many2one('utm.source', string="Source")
    mailing_id = fields.Many2one('advanced.marketing.mailing', string="Mailing", ondelete='cascade',
                                 index=True, readonly=True)
    click_ids = fields.One2many('advanced.marketing.link.click', 'link_id', string="All Clicks")
    click_count = fields.Integer("Clicks", compute='_compute_click_count')

    _code_uniq = models.Constraint('unique (code)', "This short code is already used.")

    @api.model
    def _new_code(self):
        while True:
            code = ''.join(secrets.choice(CODE_ALPHABET) for _index in range(CODE_LENGTH))
            if not self.sudo().with_context(active_test=False).search_count([('code', '=', code)], limit=1):
                return code

    @api.depends('code')
    def _compute_short_url(self):
        for link in self:
            link.short_url = f'{link.get_base_url()}/l/{link.code}' if link.code else False

    def _compute_click_count(self):
        counts = dict(self.env['advanced.marketing.link.click']._read_group(
            [('link_id', 'in', self.ids)], ['link_id'], ['__count']))
        for link in self:
            link.click_count = counts.get(link, 0)

    @api.constrains('url', 'code')
    def _check_url(self):
        for link in self:
            parts = urlsplit((link.url or '').strip())
            if parts.scheme not in ('http', 'https') or not parts.netloc:
                raise ValidationError(_("\"%s\" is not a web address. Use one that starts with https://", link.url))
            if not (link.code or '').replace('-', '').replace('_', '').isalnum():
                raise ValidationError(_("Short codes can only hold letters, numbers, dashes and underscores."))

    @api.model
    def _clean_url(self, url):
        url = (url or '').strip()
        return url if not url or '://' in url or ':' in url.split('/')[0] else f'https://{url}'

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals['url'] = self._clean_url(vals.get('url'))
            vals['name'] = vals.get('name') or vals['url']
        return super().create(vals_list)

    def write(self, vals):
        if 'url' in vals:
            vals = dict(vals, url=self._clean_url(vals['url']))
        return super().write(vals)

    def _redirect_url(self):
        """Target with the campaign, source and medium added, unless the URL already has them."""
        self.ensure_one()
        link = self.sudo()
        parts = urlsplit(link.url)
        query = parse_qsl(parts.query, keep_blank_values=True)
        present = {key for key, _value in query}
        for key, value in (
            ('utm_campaign', link.campaign_id._utm_campaign().name if link.campaign_id else False),
            ('utm_source', link.source_id.name),
            ('utm_medium', link.medium_id.name),
        ):
            if value and key not in present:
                query.append((key, value))
        return urlunsplit(parts._replace(query=urlencode(query)))

    def _register_click(self, trace=None, country_code=None):
        self.ensure_one()
        country = self.env['res.country'].sudo().search([('code', '=', country_code)], limit=1) \
            if country_code else self.env['res.country']
        self.env['advanced.marketing.link.click'].sudo().create({
            'link_id': self.id,
            'trace_id': trace.id if trace else False,
            'country_id': country.id,
        })
        if trace:
            trace._mark('clicked')

    def action_open_clicks(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('advanced_marketing.action_am_link_click')
        action['domain'] = [('link_id', '=', self.id)]
        return action

    def action_visit(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_url', 'url': self._redirect_url(), 'target': 'new'}


class AdvancedMarketingLinkClick(models.Model):
    _name = 'advanced.marketing.link.click'
    _description = 'Link Click'
    _order = 'id desc'
    _rec_name = 'link_id'

    link_id = fields.Many2one('advanced.marketing.link', required=True, ondelete='cascade', index=True)
    trace_id = fields.Many2one('advanced.marketing.trace', string="Recipient", ondelete='set null', index=True)
    campaign_id = fields.Many2one(related='link_id.campaign_id', store=True, index=True)
    click_date = fields.Datetime("Clicked On", default=fields.Datetime.now, required=True)
    country_id = fields.Many2one('res.country', string="Country")
