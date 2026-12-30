from odoo import fields, models
from odoo.exceptions import AccessError, UserError

from ..tools.planner import CompanyRemovalPlanner


class CompanyRemovalLog(models.Model):
    """What was archived or deleted with a company. For an archive it holds
    exactly which records were archived, so they can be restored."""
    _name = 'company.removal.log'
    _description = 'Company Removal'
    _order = 'create_date desc, id desc'

    name = fields.Char(string='Company', required=True, readonly=True)
    company_names = fields.Text(string='Companies Removed', readonly=True)
    # Not called company_ids: that would make the log belong to the companies.
    removed_company_ids = fields.Many2many(
        comodel_name='res.company', relation='company_removal_log_company_rel',
        column1='log_id', column2='removed_company_id',
        string='Archived Companies', readonly=True, context={'active_test': False},
    )
    # Technical states that the code depends on.
    operation = fields.Selection(
        [('archive', 'Archive'), ('delete', 'Delete')], string='Action', required=True, readonly=True)
    state = fields.Selection(
        [('archived', 'Archived'), ('restored', 'Restored'), ('deleted', 'Deleted')],
        string='Status', required=True, readonly=True)
    user_id = fields.Many2one('res.users', string='Done By', readonly=True)
    date = fields.Datetime(string='Done At', readonly=True)
    restore_user_id = fields.Many2one('res.users', string='Restored By', readonly=True)
    restore_date = fields.Datetime(string='Restored At', readonly=True)
    line_ids = fields.One2many('company.removal.log.line', 'log_id', string='Records', readonly=True)
    record_count = fields.Integer(string='Number of Records', readonly=True)
    user_changes = fields.Json(readonly=True)

    def action_restore(self):
        """Undo an archive: exactly the records it archived become active."""
        self.ensure_one()
        if not self.env.user.has_group('company_removal.group_company_archive'):
            raise AccessError(self.env._("You are not allowed to restore companies."))
        log = self.sudo()
        if log.state != 'archived':
            raise UserError(self.env._("Only an archived company can be restored."))
        companies = log.removed_company_ids.with_context(active_test=False).exists()
        if not companies:
            raise UserError(self.env._("The company has been deleted since, so it can't be restored."))
        parent = (companies.parent_id - companies).filtered(lambda company: not company.active)
        if parent:
            raise UserError(self.env._(
                "Restore %(parent)s first: it is the parent company of %(company)s.",
                parent=parent[0].name, company=log.name))

        companies.write({'active': True})
        self.env.flush_all()
        planner = CompanyRemovalPlanner(self.env, companies)
        for line in log.line_ids.filtered('record_ids'):
            # The app may have been uninstalled since.
            if line.model in self.env:
                planner.set_active(self.env[line.model]._table, line.record_ids, True)
        self.env.invalidate_all(flush=False)
        self.env.registry.clear_all_caches()

        for user_id, change in (log.user_changes or {}).items():
            user = self.env['res.users'].sudo().with_context(active_test=False).browse(int(user_id)).exists()
            if not user:
                continue
            company = companies.filtered(lambda c, change=change: c.id == change['company_id'])
            if company and company in user.company_ids:
                user.write({'company_id': company.id})
            if change['archived'] and not user.active:
                user.write({'active': True})
        log.write({
            'state': 'restored',
            'restore_user_id': self.env.uid,
            'restore_date': fields.Datetime.now(),
        })
        return log._action_open_reload()

    def _action_open_reload(self):
        """Open this record with a full page load: the company switcher only
        reads the companies when the page loads."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_url',
            'url': f'/odoo/company-removals/{self.id}',
            'target': 'self',
        }


class CompanyRemovalLogLine(models.Model):
    _name = 'company.removal.log.line'
    _description = 'Company Removal Records'
    _order = 'effect, record_count desc, name'

    log_id = fields.Many2one('company.removal.log', required=True, ondelete='cascade', index=True)
    name = fields.Char(string='Records', required=True)
    model = fields.Char(string='Model')
    effect = fields.Selection(
        [('archive', 'Archived'), ('delete', 'Deleted'), ('keep', 'Kept without company'),
         ('unlink', 'Link removed')], string='Result', required=True)
    record_count = fields.Integer(string='Number')
    record_ids = fields.Json()
