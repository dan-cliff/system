import logging
import re

from odoo import _, api, fields, models, tools
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain
from odoo.tools.safe_eval import datetime as safe_datetime
from odoo.tools.safe_eval import safe_eval, time as safe_time

_logger = logging.getLogger(__name__)

# {{first_name}}, {{partner_id.city | your town}}
MERGE_TAG = re.compile(r'\{\{\s*([a-zA-Z_][\w.]*)\s*(?:\|([^{}]*))?\}\}')
MERGE_TAG_URLS = ('unsubscribe_url', 'view_url')
MERGE_TAG_NAMES = ('name', 'first_name', 'email', 'phone', 'company') + MERGE_TAG_URLS
PRINTABLE_TYPES = (
    'char', 'text', 'integer', 'float', 'monetary', 'date', 'datetime', 'selection', 'boolean', 'many2one')


class AdvancedMarketingMergeMixin(models.AbstractModel):
    """Addresses and {{merge tags}} of recipients. Users of this mixin have a
    `company_id` and an `audience_model` (the recipients' model name)."""
    _name = 'advanced.marketing.merge.mixin'
    _description = 'Marketing Merge Tags'

    sender_user_id = fields.Many2one('res.users', string="Launched By", readonly=True, copy=False)

    def _audience_user(self):
        """The user recipients are searched and read as."""
        self.ensure_one()
        return self.sender_user_id or self.env.user

    # ------------------------------------------------------------
    # Addresses
    # ------------------------------------------------------------

    @api.model
    def _recipient_partner(self, record):
        if record._name == 'res.partner':
            return record
        try:
            return record._mail_get_partners().get(record.id, self.env['res.partner'])[:1]
        except (AccessError, AttributeError):
            return self.env['res.partner']

    @api.model
    def _recipient_values(self, record):
        """Name, email (normalised) and phone (E.164) of a recipient. Read with
        sudo: which records may be used was decided by the search."""
        record = record.sudo()
        partner = self._recipient_partner(record)
        email = False
        for fname in ('email_normalized', 'email', 'email_from'):
            if fname in record._fields and record[fname]:
                email = tools.email_normalize(record[fname], strict=False)
                if email:
                    break
        if not email and partner:
            email = partner.email_normalized
        phone = record._phone_format() if hasattr(record, '_phone_format') else False
        if not phone and partner:
            phone = partner._phone_format()
        name = False
        for fname in ('contact_name', 'partner_name'):
            if fname in record._fields and record[fname]:
                name = record[fname]
                break
        if not name:
            name = partner.name or record.display_name
        return {
            'res_model': record._name,
            'res_id': record.id,
            'name': name or '',
            'email': email or False,
            'phone': phone or False,
        }

    # ------------------------------------------------------------
    # Merge tags
    # ------------------------------------------------------------

    def _merge_tag_field(self, record, path):
        """Value of a field path, read with the sender's own access rights."""
        value = record
        for index, name in enumerate(path.split('.')):
            if not isinstance(value, models.BaseModel) or name not in value._fields:
                return ''
            value = value[:1]
            field = value._fields[name]
            if field.type not in PRINTABLE_TYPES:
                return ''
            if field.type == 'selection':
                return dict(field._description_selection(value.env)).get(value[name], '')
            raw = value[name]
            if field.type == 'date':
                return raw.strftime('%d/%m/%Y') if raw else ''
            if field.type == 'datetime':
                local = raw and fields.Datetime.context_timestamp(value, raw)
                return local.strftime('%d/%m/%Y %H:%M') if local else ''
            if field.type == 'many2one':
                value = raw
                continue
            if field.type == 'boolean':
                return _("Yes") if raw else _("No")
            if field.type in ('integer', 'float', 'monetary'):
                return tools.formatLang(value.env, raw, digits=0 if field.type == 'integer' else 2)
            return raw or ''
        return value.display_name or '' if isinstance(value, models.BaseModel) else ''

    def _render_merge_tags(self, text, recipient, urls=None, escape=None):
        """Replace the merge tags of `text`. `recipient` holds _recipient_values."""
        self.ensure_one()
        if not text or '{{' not in text:
            return text or ''
        urls = urls or {}
        record = None

        def replace(match):
            nonlocal record
            path, fallback = match.group(1), (match.group(2) or '').strip()
            if path in MERGE_TAG_URLS:
                value = urls.get(path, '')
            elif path == 'first_name':
                value = (recipient.get('name') or '').split(' ')[0]
            elif path in ('name', 'email', 'phone'):
                value = recipient.get(path) or ''
            elif path == 'company':
                value = self.company_id.name
            else:
                value = ''
                if recipient.get('res_model') in self.env and recipient.get('res_id'):
                    if record is None:
                        record = self.env[recipient['res_model']].browse(recipient['res_id'])
                        # contacts on the sender's own lists are marketing data; other records
                        # are read with the sender's access rights
                        record = (record.sudo() if record._name == 'advanced.marketing.contact'
                                  else record.with_user(self._audience_user()))
                    try:
                        value = self._merge_tag_field(record, path)
                    except (AccessError, UserError):
                        _logger.info("Merge tag %s skipped: not readable by %s", path, self._audience_user().login)
            value = str(value) if value not in (None, False, '') else fallback
            return escape(value) if escape else value

        return MERGE_TAG.sub(replace, text)

    def _check_merge_tags(self, text):
        """Names of the tags in `text` that do not exist on the recipients."""
        self.ensure_one()
        unknown = []
        for path, _fallback in MERGE_TAG.findall(text or ''):
            if path in MERGE_TAG_NAMES:
                continue
            Model = self.env.get(self.audience_model) if self.audience_model else None
            for name in path.split('.'):
                field = Model is not None and Model._fields.get(name)
                if not field or field.type not in PRINTABLE_TYPES:
                    unknown.append(path)
                    break
                Model = self.env.get(field.comodel_name) if field.type == 'many2one' else None
        return list(dict.fromkeys(unknown))


class AdvancedMarketingAudienceMixin(models.AbstractModel):
    """Who something is sent to: mailing lists, or the records of any model
    with an email address or phone number, narrowed down by a filter.

    Records of other models are always searched and read as `sender_user_id`
    (the user who launched the mailing or automation), so marketing never
    reaches records or fields that user may not see.
    """
    _name = 'advanced.marketing.audience.mixin'
    _inherit = ['advanced.marketing.merge.mixin']
    _description = 'Marketing Audience'

    audience_type = fields.Selection(
        [('lists', "Mailing Lists"), ('records', "Other Records")],
        string="Audience", default='lists', required=True,
        help="Send to the contacts of mailing lists, or to records of another app (customers, leads, ...).")
    list_ids = fields.Many2many('advanced.marketing.list', string="Mailing Lists")
    audience_model_id = fields.Many2one(
        'ir.model', string="Recipients", ondelete='cascade',
        domain=lambda self: self._audience_model_domain())
    audience_model = fields.Char(compute='_compute_audience_model', string="Recipients Model")
    audience_domain = fields.Char("Filter", default='[]')
    filter_id = fields.Many2one(
        'advanced.marketing.filter', string="Saved Filter", ondelete='set null',
        domain="[('model_id', '=', audience_model_id)]")
    audience_count = fields.Integer("Recipients Found", compute='_compute_audience_count')

    @api.model
    def _audience_model_domain(self):
        return [
            ('is_mail_thread', '=', True), ('transient', '=', False), ('abstract', '=', False),
            ('model', 'not in', ('advanced.marketing.contact', 'mail.blacklist', 'phone.blacklist', 'res.users')),
            '|', ('model', '=', 'res.partner'),
            ('field_id.name', 'in', ('email', 'email_from', 'email_normalized', 'partner_id', 'phone', 'mobile')),
        ]

    @api.depends('audience_type', 'audience_model_id')
    def _compute_audience_model(self):
        for record in self:
            if record.audience_type == 'lists':
                record.audience_model = 'advanced.marketing.contact'
            else:
                record.audience_model = record.audience_model_id.sudo().model or False

    @api.onchange('filter_id')
    def _onchange_filter_id(self):
        if self.filter_id:
            self.audience_domain = self.filter_id.domain

    @api.onchange('audience_model_id')
    def _onchange_audience_model_id(self):
        if self.filter_id.model_id != self.audience_model_id:
            self.filter_id = False
            self.audience_domain = '[]'

    @api.depends('audience_type', 'list_ids', 'audience_model_id', 'audience_domain')
    def _compute_audience_count(self):
        for record in self:
            try:
                record.audience_count = len(record._audience_search())
            except (UserError, ValueError, KeyError, TypeError):
                record.audience_count = 0

    def _audience_env_model(self):
        self.ensure_one()
        if not self.audience_model or self.audience_model not in self.env:
            return None
        user = self._audience_user()
        # active companies: the record's own company, as far as the user has it
        company = self.company_id if self.company_id in user.company_ids else user.company_id
        return self.env[self.audience_model].with_user(user).with_company(company).with_context(
            allowed_company_ids=company.ids, active_test=True)

    def _audience_eval_domain(self):
        self.ensure_one()
        try:
            return Domain(safe_eval(self.audience_domain or '[]', {
                'uid': self._audience_user().id,
                'datetime': safe_datetime,
                'time': safe_time,
                'context_today': lambda: fields.Date.context_today(self),
            }))
        except Exception as error:
            raise UserError(_("The audience filter of \"%(name)s\" is not valid: %(error)s",
                              name=self.display_name, error=error)) from error

    def _audience_search(self, extra_domain=None):
        """The recordset of recipients, before blacklist and address checks."""
        self.ensure_one()
        if self.audience_type == 'lists':
            lists = self.list_ids._origin or self.list_ids
            Contact = self.env['advanced.marketing.contact'].sudo()
            if not lists.ids:
                return Contact
            # someone who left one of the lists but is still on another one keeps receiving
            subscriptions = Domain([('list_id', 'in', lists.ids), ('opt_out', '=', False)])
            if extra_domain:
                subscriptions &= Domain(extra_domain)
            return Contact.search([('subscription_ids', 'any', subscriptions)])
        Model = self._audience_env_model()
        if Model is None:
            return self.env['advanced.marketing.contact']
        domain = self._audience_eval_domain()
        if extra_domain:
            domain &= Domain(extra_domain)
        return Model.search(domain)
