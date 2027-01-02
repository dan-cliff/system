import json
import logging
import re
import time

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)

REQUEST_PARAM = 'advanced_marketing.import_request'
BATCH = 500
# How long installing the app may spend on copying (seconds): a web request has a time limit
INSTALL_TIME = 60
# Odoo's marketing apps with their bridges to other apps, which this app replaces
OLD_MODULES = re.compile(
    r'(mass_mailing|marketing_automation|marketing_card|link_tracker|website_mass_mailing|website_sale_mass_mailing)(_\w+)?')
# What has to be readable to copy a module's data
OLD_MODELS = {'mass_mailing': 'mailing.mailing', 'marketing_card': 'card.card', 'link_tracker': 'link.tracker.code'}
TRACE_STATES = {'outgoing': 'cancelled', 'process': 'cancelled', 'pending': 'sent', 'sent': 'sent', 'open': 'opened',
                'reply': 'replied', 'bounce': 'bounced', 'error': 'failed', 'cancel': 'cancelled'}


class AdvancedMarketingLegacyImport(models.TransientModel):
    """Copies what is in Odoo's Email Marketing, SMS Marketing, Link Tracker and
    Marketing Card apps, so they can be uninstalled.

    Nothing is changed or deleted there. Every copy remembers its old id, so the
    import can be run again and only takes what is new, and links in messages
    that were already sent keep working (see models/ir_http.py).
    """
    _name = 'advanced.marketing.legacy.import'
    _description = 'Bring Over Data from Odoo Marketing Apps'

    company_id = fields.Many2one(
        'res.company', string="Into Company", required=True, default=lambda self: self.env.company,
        help="The standard apps don't keep a company on their records. Everything is put in this one.")
    summary = fields.Html(compute='_compute_summary')
    available = fields.Boolean(compute='_compute_summary')
    complete = fields.Boolean(compute='_compute_summary', help="Everything was copied.")
    uninstall_names = fields.Char(compute='_compute_uninstall_names')
    can_uninstall = fields.Boolean(compute='_compute_uninstall_names')

    @api.model
    def _stages(self):
        """(label, standard model, our model, method), in the order they build on each other."""
        stages = [
            (_("Mailing lists"), 'mailing.list', 'advanced.marketing.list', '_import_lists'),
            (_("Contacts"), 'mailing.contact', 'advanced.marketing.contact', '_import_contacts'),
            (_("Card campaigns"), 'card.campaign', 'advanced.marketing.card', '_import_cards'),
            (_("Personal cards"), 'card.card', 'advanced.marketing.card.share', '_import_card_shares'),
            (_("Mailings"), 'mailing.mailing', 'advanced.marketing.mailing', '_import_mailings'),
            (_("Sent messages"), 'mailing.trace', 'advanced.marketing.trace', '_import_traces'),
            (_("Links"), 'link.tracker.code', 'advanced.marketing.link', '_import_links'),
        ]
        return [stage for stage in stages if stage[1] in self.env]

    @api.model
    def _missing_ids(self, old_model, new_model, limit=None):
        old, new = self.env[old_model], self.env[new_model]
        old.flush_model()
        new.flush_model()
        self.env.cr.execute(
            f'SELECT o.id FROM "{old._table}" o WHERE NOT EXISTS '
            f'(SELECT 1 FROM "{new._table}" n WHERE n.legacy_id = o.id) ORDER BY o.id LIMIT %s', [limit])
        return [row[0] for row in self.env.cr.fetchall()]

    @api.depends('company_id')
    def _compute_summary(self):
        for wizard in self:
            stages = wizard.sudo()._stages()
            wizard.available = bool(stages)
            counts = [(label, len(wizard.sudo()._missing_ids(old, new))) for label, old, new, _method in stages]
            wizard.complete = not any(count for _label, count in counts)
            rows = ''.join(f'<tr><td>{label}</td><td class="text-end">{count}</td></tr>' for label, count in counts)
            wizard.summary = f'<table class="table table-sm"><tbody>{rows}</tbody></table>' if rows else False

    def action_import(self):
        self.ensure_one()
        if not self.env.user.has_group('advanced_marketing.group_am_admin'):
            raise AccessError(_("Only Marketing Manager administrators can bring over data."))
        if not self.available:
            raise UserError(_("None of Odoo's marketing apps is installed."))
        self.env['ir.config_parameter'].sudo().set_param(
            REQUEST_PARAM, json.dumps({'company_id': self.company_id.id, 'user_id': self.env.uid}))
        cron = self.env.ref('advanced_marketing.ir_cron_am_import').sudo()
        cron.active = True
        cron._trigger()
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'type': 'success', 'sticky': True, 'next': {'type': 'ir.actions.act_window_close'},
                       'message': _("The data is being copied in the background. You get a message when it is done. "
                                    "Keep the standard apps installed until then.")},
        }

    @api.model
    def _cron_import(self):
        """Copy a batch at a time; what was copied stays copied if it is interrupted."""
        params = self.env['ir.config_parameter'].sudo()
        request = json.loads(params.get_param(REQUEST_PARAM) or '{}')
        if not request:
            return
        company = self.env['res.company'].browse(request['company_id']).exists() or self.env.company
        user = self.env['res.users'].browse(request['user_id']).exists() or self.env.user
        Cron = self.env['ir.cron']
        totals = self._copy_all(company, lambda count: Cron._commit_progress(count, remaining=1))
        if totals is None:
            self.env.ref('advanced_marketing.ir_cron_am_import')._trigger()
            return
        params.set_param(REQUEST_PARAM, False)
        self._notify_users(user, _("Your marketing data was brought over"), _(
            "Marketing Manager now holds the data of Odoo's marketing apps. %s. You can uninstall those apps with the "
            "button under Configuration > Bring Over Marketing Data.", ', '.join(totals)))
        Cron._commit_progress(remaining=0, deactivate=True)

    @api.model
    def _notify_users(self, users, subject, body):
        for user in users:
            user.partner_id.message_notify(partner_ids=user.partner_id.ids, subject=subject, body=body)

    @api.model
    def _copy_all(self, company, go_on):
        """Copy everything that wasn't copied yet.

        :param go_on: called with the size of each batch; copying stops when it returns nothing
        :return: what was copied, as text per stage, or None when it was stopped
        """
        importer = self.sudo().with_company(company).with_context(
            tracking_disable=True, mail_create_nosubscribe=True, mail_create_nolog=True, active_test=False)
        totals = []
        for label, old, new, method in importer._stages():
            count = 0
            while ids := importer._missing_ids(old, new, BATCH):
                getattr(importer, method)(importer.env[old].browse(ids), company)
                importer.env.flush_all()
                if importer._missing_ids(old, new, BATCH)[:1] == ids[:1]:
                    raise UserError(f'{label}: {ids[0]} could not be copied')
                count += len(ids)
                if not go_on(len(ids)):
                    return None
                importer.env.invalidate_all()
            totals.append(f'{label}: {count}')
        return totals

    # ------------------------------------------------------------
    # Uninstalling the apps this one replaces
    # ------------------------------------------------------------

    @api.model
    def _old_modules(self):
        """(to uninstall, to keep): Odoo's installed marketing modules. One that another
        app needs is kept, as uninstalling it would uninstall that app too: Link Tracker
        is used by eCommerce loyalty, for one."""
        Module = self.env['ir.module.module'].sudo()
        installed = Module.search([('state', 'in', ('installed', 'to upgrade'))]).filtered(
            lambda module: OLD_MODULES.fullmatch(module.name))
        keep = installed.filtered(lambda module: module.downstream_dependencies() - module - installed)
        return installed - keep, keep

    @api.model
    def _all_copied(self):
        modules, keep = self._old_modules()
        names = set((modules | keep).mapped('name'))
        # an app whose data can't be read would look as if it had none
        return all(model in self.env for name, model in OLD_MODELS.items() if name in names) \
            and not any(self._missing_ids(old, new, 1) for _label, old, new, _method in self.sudo()._stages())

    @api.depends('company_id')
    def _compute_uninstall_names(self):
        modules, _keep = self._old_modules()
        for wizard in self:
            wizard.uninstall_names = ', '.join(modules.sorted('shortdesc').mapped('shortdesc'))
            wizard.can_uninstall = bool(modules) and self.env.user.has_group('base.group_system')

    def action_uninstall(self):
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_("Only administrators of the system can uninstall apps."))
        if not self._all_copied():
            raise UserError(_("Bring over your data first: some of it was not copied yet."))
        modules, _keep = self._old_modules()
        return modules.sudo(False).button_immediate_uninstall() if modules else False

    @api.model
    def _replace_old_apps(self):
        """When this app is installed: take over the data of Odoo's marketing apps, then
        have them uninstalled. Odoo saves the copy before it uninstalls anything. Without
        a complete copy they stay installed."""
        modules, keep = self._old_modules()
        if not modules | keep:
            return
        admins = self.env.ref('base.group_system').all_user_ids.filtered(lambda user: user.active and not user.share)
        company = self.env.ref('base.main_company', raise_if_not_found=False) or self.env.company
        deadline = time.monotonic() + INSTALL_TIME
        try:
            with self.env.cr.savepoint():
                totals = self._copy_all(company, lambda count: time.monotonic() < deadline)
                complete = totals is not None and self._all_copied()
        except Exception:
            _logger.exception("The data of Odoo's marketing apps could not be copied: they stay installed")
            self.env.invalidate_all()
            self._notify_users(admins, _("Odoo's marketing apps are still installed"), _(
                "Their data could not be copied to Marketing Manager, so they were not uninstalled. Try again under "
                "Configuration > Bring Over Marketing Data; the details of the problem are in the server log."))
            return
        if not complete:
            # too much for one go: the rest follows in the background
            self.env['ir.config_parameter'].sudo().set_param(
                REQUEST_PARAM, json.dumps({'company_id': company.id, 'user_id': self.env.ref('base.user_admin').id}))
            cron = self.env.ref('advanced_marketing.ir_cron_am_import').sudo()
            cron.active = True
            cron._trigger()
            self._notify_users(admins, _("Odoo's marketing apps are still installed"), _(
                "There is a lot of data to copy to Marketing Manager. The rest is being copied in the background. When "
                "that is done, uninstall them with the button under Configuration > Bring Over Marketing Data."))
            return
        names = ', '.join(modules.sorted('shortdesc').mapped('shortdesc'))
        body = _("Marketing Manager now holds the data of Odoo's marketing apps (%(totals)s) and replaces them. "
                 "Uninstalled: %(names)s.", totals=', '.join(totals), names=names or _("none"))
        if keep:
            body += ' ' + _("Still installed, because other apps need them: %s.",
                            ', '.join(keep.sorted('shortdesc').mapped('shortdesc')))
        drafts = self.env['advanced.marketing.mailing'].sudo().search_count(
            [('legacy_id', '!=', False), ('state', '=', 'draft')])
        if drafts:
            body += ' ' + _("%s mailings were not sent yet and are now drafts: open them to send them.", drafts)
        self._notify_users(admins, _("Marketing Manager replaced Odoo's marketing apps"), body)
        if modules:
            _logger.info("Uninstalling the apps Marketing Manager replaces: %s", ', '.join(modules.mapped('name')))
            # done by Odoo at the end of this installation
            modules.button_uninstall()

    # ------------------------------------------------------------
    # Stages
    # ------------------------------------------------------------

    def _map(self, model, old_ids):
        """{old id: new id}"""
        records = self.env[model].search_fetch([('legacy_id', 'in', list(old_ids))], ['legacy_id'])
        return {record.legacy_id: record.id for record in records}

    def _named(self, model, names):
        """Options with these names, created when missing."""
        Model = self.env[model]
        result = Model
        for name in names:
            result |= Model.search([('name', '=', name)], limit=1) or Model.create({'name': name})
        return result

    def _campaign(self, utm_campaign, company):
        if not utm_campaign:
            return self.env['advanced.marketing.campaign']
        Campaign = self.env['advanced.marketing.campaign']
        return Campaign.search([('utm_campaign_id', '=', utm_campaign.id)], limit=1) or Campaign.create({
            'name': utm_campaign.title or utm_campaign.name, 'utm_campaign_id': utm_campaign.id,
            'company_id': company.id, 'responsible_person_id': utm_campaign.user_id.id})

    def _import_lists(self, records, company):
        self.env['advanced.marketing.list'].create([{
            'name': record.name, 'active': record.active, 'is_public': record.is_public, 'company_id': company.id,
            'responsible_person_id': record.create_uid.id, 'legacy_id': record.id} for record in records])

    def _import_contacts(self, records, company):
        contacts = self.env['advanced.marketing.contact'].create([{
            'name': record.name or record.email, 'email': record.email,
            'phone': record.mobile if 'mobile' in record._fields else False,
            'company_name': record.company_name, 'country_id': record.country_id.id,
            'tag_ids': [(6, 0, self._named('advanced.marketing.tag', record.tag_ids.mapped('name')).ids)],
            'message_bounce': record.message_bounce, 'company_id': company.id,
            'responsible_person_id': record.create_uid.id, 'legacy_id': record.id} for record in records])
        lists = self._map('advanced.marketing.list', records.subscription_ids.list_id.ids)
        self.env['advanced.marketing.subscription'].create([{
            'contact_id': contact.id, 'list_id': lists[subscription.list_id.id], 'opt_out': subscription.opt_out,
            'opt_out_date': subscription.opt_out_datetime,
            'reason_id': self._named('advanced.marketing.optout.reason',
                                     subscription.opt_out_reason_id.mapped('name')).id,
        } for record, contact in zip(records, contacts) for subscription in record.subscription_ids
            if subscription.list_id.id in lists])

    def _import_cards(self, records, company):
        # texts that came from a field of the recipient become a merge tag
        def text(record, name):
            path = record[f'{name}_path'] if record[f'{name}_dyn'] else False
            return '{{%s}}' % path if path else record[name]

        for record in records:
            model = self.env['ir.model']._get(record.res_model)
            lines = [text(record, name) for name in ('content_section', 'content_sub_section1', 'content_sub_section2')]
            self.env['advanced.marketing.card'].create({
                'name': record.name, 'active': record.active, 'company_id': company.id, 'model_id': model.id,
                'responsible_person_id': record.user_id.id, 'background_image': record.content_background,
                'header': text(record, 'content_header'), 'sub_header': text(record, 'content_sub_header'),
                'body': '\n'.join(line for line in lines if line), 'button_label': record.content_button,
                'target_url': record.target_url or self.get_base_url(), 'share_text': record.post_suggestion,
                'request_title': record.request_title, 'request_description': record.request_description,
                'reward_url': record.reward_target_url, 'legacy_id': record.id,
                'tag_ids': [(6, 0, self._named('advanced.marketing.tag', record.tag_ids.mapped('name')).ids)]})

    def _import_card_shares(self, records, company):
        cards = self._map('advanced.marketing.card', records.campaign_id.ids)
        self.env['advanced.marketing.card.share'].create([{
            'card_id': cards[record.campaign_id.id], 'res_model': record.res_model, 'res_id': record.res_id,
            'image': record.with_context(bin_size=False).image, 'legacy_id': record.id,
            'open_date': record.write_date if record.share_status else False,
            'share_date': record.write_date if record.share_status == 'shared' else False} for record in records])

    def _import_mailings(self, records, company):
        lists = self._map('advanced.marketing.list', records.contact_list_ids.ids)
        cards = self._map('advanced.marketing.card', records.card_campaign_id.ids) \
            if 'card_campaign_id' in records._fields else {}
        for record in records:
            sms = record.mailing_type == 'sms'
            on_lists = record.mailing_model_real in ('mailing.contact', 'mailing.list')
            body = str(record.body_html or '').replace('/unsubscribe_from_list', '{{unsubscribe_url}}')
            vals = {
                'channel': 'sms' if sms else 'email', 'subject': record.subject or record.name or _("Mailing"),
                'active': record.active, 'company_id': company.id, 'legacy_id': record.id,
                # queued mailings come over as drafts: who got one already is skipped
                'state': 'sent' if record.state == 'done' else 'draft',
                'sent_date': record.sent_date, 'recipients_ready': record.state == 'done',
                'responsible_person_id': record.user_id.id,
                'campaign_id': self._campaign(record.campaign_id, company).id,
                'audience_type': 'lists' if on_lists else 'records',
                'list_ids': [(6, 0, [lists[i] for i in record.contact_list_ids.ids if i in lists])],
                'audience_model_id': False if on_lists else self.env['ir.model']._get(record.mailing_model_real).id,
                'audience_domain': '[]' if on_lists else record.mailing_domain or '[]',
            }
            if sms:
                vals['sms_body'] = record.body_plaintext
            else:
                vals.update(
                    preview_text=record.preview, email_from=record.email_from, reply_to=record.reply_to,
                    card_id=cards.get(record.card_campaign_id.id) if cards else False,
                    design={'version': 1, 'settings': {'width': 700}, 'blocks': [
                        {'id': 'old', 'type': 'html', 'html': body, 'padding': 0}]})
            mailing = self.env['advanced.marketing.mailing'].create(vals)
            if not sms and record.attachment_ids:
                # copies: files of a record that is gone can't be opened
                mailing.attachment_ids = [(6, 0, [attachment.copy({
                    'name': attachment.name, 'res_model': mailing._name, 'res_id': mailing.id}).id
                    for attachment in record.attachment_ids])]

    def _import_traces(self, records, company):
        mailings = self._map('advanced.marketing.mailing', records.mass_mailing_id.ids)
        contacts = self._map('advanced.marketing.contact',
                             records.filtered(lambda r: r.model == 'mailing.contact').mapped('res_id'))
        placeholder = None
        vals_list = []
        for record in records:
            mailing_id = mailings.get(record.mass_mailing_id.id)
            if not mailing_id:
                # a message of a mailing that was deleted: kept together under one archived mailing
                placeholder = placeholder or self._deleted_mailing(company)
                mailing_id = placeholder.id
            on_contact = record.model == 'mailing.contact'
            phone = record.sms_number if 'sms_number' in record._fields else False
            vals_list.append({
                'legacy_id': record.id, 'mailing_id': mailing_id, 'is_test': record.is_test_trace,
                'legacy_code': record.sms_code if 'sms_code' in record._fields else False,
                'res_model': 'advanced.marketing.contact' if on_contact else record.model,
                'res_id': contacts.get(record.res_id, False) if on_contact else record.res_id,
                'recipient_name': record.email or phone, 'email': record.email, 'phone': phone,
                'message_id': record.message_id, 'error': record.failure_reason or False,
                'state': 'clicked' if record.links_click_datetime and record.trace_status in ('sent', 'open')
                         else TRACE_STATES.get(record.trace_status, 'sent'),
                'sent_date': record.sent_datetime, 'open_date': record.open_datetime,
                'click_date': record.links_click_datetime, 'reply_date': record.reply_datetime,
                'bounce_date': record.write_date if record.trace_status == 'bounce' else False})
        self.env['advanced.marketing.trace'].create(vals_list)

    def _deleted_mailing(self, company):
        Mailing = self.env['advanced.marketing.mailing']
        name = _("Deleted mailings (brought over)")
        return Mailing.search([('subject', '=', name), ('company_id', '=', company.id)], limit=1) or Mailing.create({
            'subject': name, 'active': False, 'state': 'sent', 'company_id': company.id})

    def _import_links(self, records, company):
        """One link per short code: old codes keep working after the link got a new one."""
        Link = self.env['advanced.marketing.link']
        mailings = self._map('advanced.marketing.mailing', records.link_id.mass_mailing_id.ids) \
            if 'mass_mailing_id' in records.link_id._fields else {}
        taken = set(Link.search([('code', 'in', records.mapped('code'))]).mapped('code'))
        for record in records:
            old = record.link_id
            url = old.absolute_url or old.url or ''
            if not url.startswith(('http://', 'https://')):
                url = self.get_base_url() + ('' if url.startswith('/') else '/') + url
            link = Link.create({
                'legacy_id': record.id, 'code': Link._new_code() if record.code in taken else record.code,
                'url': url, 'name': old.title or url, 'button_label': old.label, 'company_id': company.id,
                'responsible_person_id': old.create_uid.id,
                'campaign_id': self._campaign(old.campaign_id, company).id, 'medium_id': old.medium_id.id,
                'source_id': old.source_id.id,
                'mailing_id': mailings.get(old.mass_mailing_id.id) if mailings else False})
            if record == old.link_code_ids.sorted('id')[-1:]:
                clicks = old.link_click_ids
                traces = self._map('advanced.marketing.trace', clicks.mailing_trace_id.ids) \
                    if 'mailing_trace_id' in clicks._fields else {}
                self.env['advanced.marketing.link.click'].create([{
                    'link_id': link.id, 'click_date': click.create_date, 'country_id': click.country_id.id,
                    'trace_id': traces.get(click.mailing_trace_id.id) if traces else False} for click in clicks])
