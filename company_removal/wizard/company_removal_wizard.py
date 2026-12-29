import logging

import psycopg2

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from ..tools.planner import KEPT, CompanyRemovalPlanner

_logger = logging.getLogger(__name__)

GROUPS = {
    'archive': 'company_removal.group_company_archive',
    'delete': 'company_removal.group_company_delete',
}


class CompanyRemovalWizard(models.TransientModel):
    _name = 'company.removal.wizard'
    _description = 'Archive or Delete Company'

    target_id = fields.Many2one(
        'res.company', string='Company', required=True, readonly=True, ondelete='cascade',
        context={'active_test': False})
    target_name = fields.Char(related='target_id.name', string='Company Name')
    operation = fields.Selection(
        [('archive', 'Archive'), ('delete', 'Delete')], required=True, readonly=True)
    branch_names = fields.Char(string='Branches Included', readonly=True)
    archive_user_names = fields.Text(string='Users to Archive', readonly=True)
    move_user_names = fields.Text(string='Users to Move', readonly=True)
    line_ids = fields.One2many('company.removal.wizard.line', 'wizard_id', string='Records', readonly=True)
    blockers = fields.Text(readonly=True)
    attention = fields.Text(readonly=True)
    accept_attention = fields.Boolean(string='I understand, continue anyway')
    confirm_name = fields.Char(string='Type the company name to confirm')

    @api.model
    def _check_allowed(self, operation):
        if not self.env.user.has_group(GROUPS[operation]):
            raise AccessError(
                self.env._("You are not allowed to archive or restore companies.") if operation == 'archive'
                else self.env._("You are not allowed to delete companies."))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._check_allowed(vals['operation'])
        wizards = super().create(vals_list)
        for wizard in wizards:
            wizard._fill_preview()
        return wizards

    def _action_open(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Archive Company") if self.operation == 'archive' else self.env._("Delete Company"),
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    # ------------------------------------------------------------------
    # Preview
    # ------------------------------------------------------------------
    def _companies(self):
        """The company and all of its branches, at any depth."""
        self.ensure_one()
        return self.env['res.company'].sudo().with_context(active_test=False).search(
            [('id', 'child_of', self.target_id.id)])

    def _fallback_company(self, companies):
        """Where users left without a company go: the nearest parent company,
        else the main company."""
        parent = self.target_id.sudo().parent_id
        while parent and not parent.active:
            parent = parent.parent_id
        return parent or self.env['res.company']._get_main_company()

    def _fill_preview(self):
        self.ensure_one()
        companies = self._companies()
        to_move, to_archive = self._split_users(companies)
        # Planning changes nothing; undoing it releases the locks on the
        # hundreds of tables it read.
        savepoint = self.env.cr.savepoint()
        try:
            planner = CompanyRemovalPlanner(self.env, companies).plan(self.operation == 'delete')
            blockers = self._get_blockers(companies, planner)
            attention = self._get_attention(planner)
            lines = self._result_lines(planner)
        except psycopg2.errors.OutOfMemory as error:
            raise self._lock_error() from error
        finally:
            savepoint.close(rollback=True)
        self.sudo().write({
            'branch_names': ', '.join((companies - self.target_id).mapped('name')),
            'archive_user_names': ', '.join(to_archive.mapped('name')),
            'move_user_names': ', '.join(
                user.name for user, _company in to_move if user.active and user not in to_archive),
            'blockers': '\n'.join(blockers),
            'attention': '\n'.join(attention),
            'line_ids': [fields.Command.clear()] + [
                fields.Command.create({key: line[key] for key in ('name', 'model', 'effect', 'record_count')})
                for line in lines
            ],
        })

    def _lock_error(self):
        return UserError(self.env._(
            "Nothing was changed: this company touches more tables at once than the database server allows. "
            "Raise PostgreSQL's max_locks_per_transaction setting (e.g. to 256), restart it and try again."))

    def _result_lines(self, planner):
        """One line per kind of record, as shown in the preview and the log."""
        lines = []

        def add(table, effect, count, ids=None):
            model = planner._model(table)
            if model is None or model._transient:
                return
            lines.append({
                'name': self.env['ir.model']._get(model._name).name or model._description,
                'model': model._name,
                'effect': effect,
                'record_count': count,
                'record_ids': ids,
            })

        if self.operation == 'archive':
            for table, ids in planner.archivable().items():
                add(table, 'archive', len(ids), ids)
        else:
            for table, count in planner.counts().items():
                if table != 'ir_model_data':
                    add(table, 'delete', count)
            for table, count in planner.counts(KEPT).items():
                add(table, 'keep', count)
            for table, count in planner.link_counts().items():
                add(table, 'unlink', count)
        return lines

    def _get_blockers(self, companies, planner):
        """Reasons the company can't be archived or deleted at all."""
        blockers = []
        main = self.env['res.company']._get_main_company()
        if main in companies:
            blockers.append(self.env._(
                "%s is the main company: Odoo itself relies on it, so it can't be archived or deleted. "
                "Rename it instead.", main.name))
        if self.operation == 'archive' and not self.target_id.sudo().active:
            blockers.append(self.env._("%s is already archived.", self.target_id.name))
        if self.operation == 'archive' and 'website' in self.env:
            # Websites can't be archived, and Odoo refuses to archive their company.
            websites = self.env['website'].sudo().search([('company_id', 'in', companies.ids)])
            if websites:
                blockers.append(self.env._(
                    "These websites would stay online: %s. Move them to another company (Website › Configuration › "
                    "Settings) or delete them first.", ', '.join(websites.mapped('name'))))
        user = self.env.user
        if not user._is_superuser() and not self._remaining_companies(user, companies):
            blockers.append(self.env._(
                "You have no other company to work in. Give yourself access to another company first."))
        for edge, rows in planner.conflicts:
            blockers.append(self._describe_conflict(planner, edge, rows))
        return blockers

    def _describe_conflict(self, planner, edge, rows):
        def names(table, ids):
            model = planner._model(table)
            if model is None:
                return ', '.join(f'{table} {record_id}' for record_id in ids)
            records = model.sudo().with_context(active_test=False).browse(ids)
            # Models without a name of their own show as "model,id".
            return ', '.join(
                f'#{record.id}' if record.display_name in (False, '', f'{record._name},{record.id}')
                else record.display_name for record in records)

        model = planner._model(edge.table)
        kind = self.env['ir.model']._get(model._name).name if model is not None else edge.table
        record_ids = list(dict.fromkeys(row[0] for row in rows))
        target_ids = list(dict.fromkeys(row[1] for row in rows))
        return self.env._(
            "Another company's records depend on this one. %(kind)s (%(count)s): %(records)s need %(targets)s. "
            "Change or delete them first.",
            kind=kind, count=len(record_ids),
            records=names(edge.table, record_ids[:3]) + ('…' if len(record_ids) > 3 else ''),
            targets=names(edge.target, target_ids[:3]) + ('…' if len(target_ids) > 3 else ''))

    def _get_attention(self, planner):
        """Unfinished work, or records that are normally kept."""
        result = []
        counts = planner.counts()
        for model_name, domain, label in self.env['res.company']._company_removal_attention(self.operation):
            if model_name not in self.env or self.env[model_name]._table not in counts:
                continue
            model = self.env[model_name].sudo().with_context(active_test=False)
            count = model.search_count([('id', 'in', planner.ids(model._table))] + domain)
            if count:
                result.append(f'{count} {label}')
        return result

    # ------------------------------------------------------------------
    # Users
    # ------------------------------------------------------------------
    def _remaining_companies(self, user, companies):
        return user.sudo().with_context(active_test=False).company_ids.filtered('active') - companies

    def _system_users(self):
        """Users Odoo itself needs: they are moved, never archived."""
        users = self.env['res.users'].sudo().with_context(active_test=False)
        users |= users.browse(self.env.ref('base.user_root').id) | self.env.user
        for xmlid in ('base.public_user', 'base.default_user', 'base.template_portal_user_id'):
            users |= self.env.ref(xmlid, raise_if_not_found=False) or users.browse()
        return users

    def _split_users(self, companies):
        """Users whose default company goes: ``([(user, new company), ...],
        users to archive)``. A user keeps working in another of their
        companies, and is archived when there is none."""
        users = self.env['res.users'].sudo().with_context(active_test=False).search(
            [('company_id', 'in', companies.ids)])
        fallback = self._fallback_company(companies)
        system_users = self._system_users()
        to_move, to_archive = [], users.browse()
        for user in users:
            remaining = self._remaining_companies(user, companies)
            if remaining:
                to_move.append((user, fallback if fallback in remaining else remaining[0]))
            elif user in system_users:
                to_move.append((user, fallback))
            elif self.operation == 'delete' or user.active:
                if user.active:
                    to_archive |= user
                if self.operation == 'delete':
                    # The database needs every user to have a company.
                    to_move.append((user, fallback))
        return to_move, to_archive

    def _update_users(self, companies):
        """Returns ``{user id: what changed}``, to restore an archive."""
        to_move, to_archive = self._split_users(companies)
        changes = {}
        for user in to_archive:
            changes[str(user.id)] = {'company_id': user.company_id.id, 'archived': True}
        to_archive.write({'active': False})
        for user, company in to_move:
            changes.setdefault(str(user.id), {'company_id': user.company_id.id, 'archived': False})
            user.write({
                'company_id': company.id,
                'company_ids': [fields.Command.link(company.id)],
            })
        return changes

    # ------------------------------------------------------------------
    # Run
    # ------------------------------------------------------------------
    def action_confirm(self):
        self.ensure_one()
        try:
            with self.env.cr.savepoint():
                return self._confirm()
        except psycopg2.errors.OutOfMemory as error:
            raise self._lock_error() from error

    def _confirm(self):
        self._check_allowed(self.operation)
        name = self.target_id.sudo().name
        if (self.confirm_name or '').strip() != name.strip():
            raise UserError(self.env._("Type the company's name exactly as shown to confirm: %s", name))

        # Work it all out again: things may have changed since the preview.
        operation = self.operation
        companies = self._companies()
        planner = CompanyRemovalPlanner(self.env, companies).plan(operation == 'delete')
        blockers = self._get_blockers(companies, planner)
        if blockers:
            raise UserError('\n\n'.join(blockers))
        attention = self._get_attention(planner)
        if attention and (not self.accept_attention or '\n'.join(attention) != (self.attention or '')):
            raise UserError(self.env._(
                "This company still has the following. Open the preview again and tick the box to continue:\n%s",
                '\n'.join(attention)))

        lines = self._result_lines(planner)
        values = {
            'name': name,
            'company_names': '\n'.join(companies.mapped('name')),
            'operation': operation,
            'state': 'archived' if operation == 'archive' else 'deleted',
            'user_id': self.env.uid,
            'date': fields.Datetime.now(),
            'record_count': sum(line['record_count'] for line in lines if line['effect'] == operation),
            'line_ids': [fields.Command.create(line) for line in lines],
        }
        # From here on work from a company that stays.
        user = self.env.user
        remaining = self._remaining_companies(user, companies) or self._fallback_company(companies)
        self = self.with_context(allowed_company_ids=remaining[:1].ids)
        Log = self.env['company.removal.log'].sudo()

        if operation == 'archive':
            values['user_changes'] = self._update_users(companies)
            values['removed_company_ids'] = [fields.Command.set(companies.filtered('active').ids)]
            companies.filtered('active').write({'active': False})
            self.env.flush_all()
            # Looked up again: the archived users' contacts can go now too.
            lines = self._result_lines(planner)
            for line in lines:
                planner.set_active(self.env[line['model']]._table, line['record_ids'], False)
            values['line_ids'] = [fields.Command.create(line) for line in lines]
            values['record_count'] = sum(line['record_count'] for line in lines)
            self.env.invalidate_all(flush=False)
            self.env.registry.clear_all_caches()
        else:
            self._update_users(companies)
            self.env.flush_all()
            try:
                planner.execute_delete()
            except psycopg2.IntegrityError as error:
                _logger.warning("Deleting company %s was refused by the database", name, exc_info=True)
                raise UserError(self.env._(
                    "Nothing was deleted: the database refused, because something that stays still needs a "
                    "record of this company.\n\n%s", error)) from error

        _logger.info("User #%s: %s of companies %s (%s)", self.env.uid, operation, companies.ids, name)
        return Log.create(values)._action_open_reload()


class CompanyRemovalWizardLine(models.TransientModel):
    _name = 'company.removal.wizard.line'
    _description = 'Company Removal Preview'
    _order = 'effect, record_count desc, name'

    wizard_id = fields.Many2one('company.removal.wizard', required=True, ondelete='cascade')
    name = fields.Char(string='Records')
    model = fields.Char(string='Model')
    effect = fields.Selection(
        [('archive', 'Archive'), ('delete', 'Delete'), ('keep', 'Keep without company'),
         ('unlink', 'Remove link only')], string='What Happens')
    record_count = fields.Integer(string='Number')
