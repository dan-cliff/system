from odoo import api, fields, models
from odoo.exceptions import UserError


class ResCompany(models.Model):
    _inherit = 'res.company'

    company_can_archive = fields.Boolean(compute='_compute_company_removal')
    company_can_delete = fields.Boolean(compute='_compute_company_removal')
    # Used by the form instead of ``active``, which would add Odoo's own
    # Archive (of the company alone) to its Actions menu.
    company_is_archived = fields.Boolean(compute='_compute_company_removal')

    @api.depends('active')
    @api.depends_context('uid')
    def _compute_company_removal(self):
        main = self._get_main_company()
        can_archive = self.env.user.has_group('company_removal.group_company_archive')
        can_delete = self.env.user.has_group('company_removal.group_company_delete')
        for company in self:
            company.company_can_archive = can_archive and company != main
            company.company_can_delete = can_delete and company != main
            company.company_is_archived = not company.active

    # Archive / Unarchive in the Actions menu of the Companies lists (which set
    # ``company_removal_ui``) go through the same steps as the form's buttons.
    # Code that archives a company is left alone.
    def action_archive(self):
        if self.env.context.get('company_removal_ui'):
            return self._action_company_removal('archive')
        return super().action_archive()

    def action_unarchive(self):
        if self.env.context.get('company_removal_ui'):
            if len(self) != 1:
                raise UserError(self.env._("Restore one company at a time."))
            return self.action_company_restore()
        return super().action_unarchive()

    def action_all_company_branches(self):
        action = super().action_all_company_branches()
        action['context'] = {**(action.get('context') or {}), 'company_removal_ui': True}
        return action

    def action_company_archive_wizard(self):
        return self._action_company_removal('archive')

    def action_company_delete_wizard(self):
        return self._action_company_removal('delete')

    def _action_company_removal(self, operation):
        if len(self) != 1:
            raise UserError(self.env._("Archive or delete one company at a time."))
        wizard = self.env['company.removal.wizard'].create({
            'target_id': self.id,
            'operation': operation,
        })
        return wizard._action_open()

    def action_company_restore(self):
        """Restore an archived company, with the records archived with it."""
        self.ensure_one()
        self.env['company.removal.wizard']._check_allowed('archive')
        log = self.env['company.removal.log'].sudo().search([
            ('removed_company_ids', 'in', self.ids), ('state', '=', 'archived'),
        ], limit=1)
        if log:
            return log.with_user(self.env.user).action_restore()
        # Archived without Company Removal: there is only the company itself.
        if self.parent_id and not self.parent_id.sudo().active:
            raise UserError(self.env._("Restore its parent company %s first.", self.parent_id.sudo().name))
        self.sudo().write({'active': True})
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    @api.model
    def _company_removal_attention(self, operation):
        """What the user is warned about, and has to accept, before a company
        is archived or deleted: ``(model, domain, label)``. Only the company's
        own records count; models that aren't installed are skipped. Extend it
        to add an app's own.
        """
        if operation == 'archive':
            return [
                ('account.move', [('state', '=', 'draft')], self.env._("draft journal entries or invoices")),
                ('account.move', [
                    ('state', '=', 'posted'), ('move_type', '!=', 'entry'),
                    ('payment_state', 'in', ('not_paid', 'partial')),
                ], self.env._("unpaid invoices or bills")),
                ('pos.session', [('state', '!=', 'closed')], self.env._("open point of sale sessions")),
                ('stock.picking', [('state', 'not in', ('done', 'cancel'))], self.env._("unfinished stock transfers")),
                ('mrp.production', [('state', 'not in', ('done', 'cancel'))],
                 self.env._("unfinished manufacturing orders")),
                ('payroll.run', [('state', 'in', ('draft', 'approved'))], self.env._("unpaid pay runs")),
                ('signr.request', [('state', '=', 'sent')], self.env._("documents waiting for signatures")),
            ]
        return [
            ('account.move', [('state', '=', 'posted')], self.env._("posted journal entries and invoices")),
            ('payroll.run', [('state', 'in', ('approved', 'paid'))], self.env._("approved or paid pay runs")),
            ('stock.move', [('state', '=', 'done')], self.env._("completed stock moves")),
            ('hr.employee', [], self.env._("employees and their history")),
            ('signr.request', [('state', '=', 'signed')], self.env._("signed documents")),
            ('website', [], self.env._("websites and their pages")),
        ]
