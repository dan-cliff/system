import re
import unicodedata

from odoo import api, fields, models
from odoo.exceptions import UserError


class EmEvent(models.Model):
    _inherit = 'em.event'

    helpdesk_team_id = fields.Many2one(
        'helpdesk.team', string='Help Desk Team', tracking=True, ondelete='set null', check_company=True,
        help='Its web form and email address become the Help Page and Help Email of the event.')
    em_ticket_count = fields.Integer('Ticket Count', compute='_compute_em_ticket_count')

    def _compute_em_ticket_count(self):
        Ticket = self.env['helpdesk.ticket']
        counts = {}
        if Ticket.has_access('read'):
            counts = dict(Ticket._read_group(
                [('team_id', 'in', self.helpdesk_team_id.ids)], ['team_id'], ['__count']))
        for event in self:
            event.em_ticket_count = counts.get(event.helpdesk_team_id, 0)

    def _em_help_values(self):
        """The Help Page and Help Email of the event's team."""
        self.ensure_one()
        team = self.helpdesk_team_id.sudo()
        base_url = (self.website_id or self.company_id).get_base_url()
        return {
            'help_url': f'{base_url}{team.website_form_url}' if team.use_website_form and team.id else False,
            'help_email': team.alias_id.alias_full_name if team.alias_name and team.alias_domain_id else False,
        }

    @api.onchange('helpdesk_team_id')
    def _onchange_helpdesk_team_id(self):
        if self.helpdesk_team_id:
            self.update({name: value for name, value in self._em_help_values().items() if value})

    def _em_alias_name(self):
        """An unused email name made from the event's, e.g. spring-market."""
        self.ensure_one()
        text = unicodedata.normalize('NFKD', self.name).encode('ascii', 'ignore').decode()
        base = re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-') or f'event-{self.id}'
        Alias = self.env['mail.alias'].sudo()
        name, number = base, 1
        while Alias.search_count([('alias_name', '=', name)], limit=1):
            number += 1
            name = f'{base}-{number}'
        return name

    def action_em_create_helpdesk_team(self):
        self.ensure_one()
        self.check_access('write')
        if self.helpdesk_team_id:
            raise UserError(self.env._('This event already has a Help Desk Team.'))
        # sudo: setting up a team is part of planning the event, which the user may do.
        self.helpdesk_team_id = self.env['helpdesk.team'].sudo().create({
            'name': self.name, 'company_id': self.company_id.id, 'alias_name': self._em_alias_name(),
            'use_website_form': True, 'member_ids': [fields.Command.set(self.user_id.ids)],
        }).id
        self.write({name: value for name, value in self._em_help_values().items() if value})
        if not self.help_email:
            return {
                'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {
                    'type': 'warning', 'sticky': True,
                    'message': self.env._('The team was created, but it has no email address yet: set an email '
                                          'domain for %s in Settings.', self.company_id.name),
                    'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
                },
            }
        return True

    def action_view_em_tickets(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('helpdesk_management.helpdesk_ticket_action_main')
        action.update(domain=[('team_id', '=', self.helpdesk_team_id.id)],
                      context={'default_team_id': self.helpdesk_team_id.id})
        return action

    def _em_series_values(self):
        return {**super()._em_series_values(), 'helpdesk_team_id': self.helpdesk_team_id.id}
