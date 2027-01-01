from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command


class EmSignatureWizard(models.TransientModel):
    """Send a Sign'r template to several registrations at once. Everything runs
    with the user's own Sign'r rights."""
    _name = 'em.signature.wizard'
    _description = 'Request Signatures for an Event'

    event_id = fields.Many2one('em.event', string='Event')
    audience = fields.Selection([('vendor', 'Vendors'), ('attendee', 'Attendees'), ('all', 'Everyone')], string='Send To')
    skip_signed = fields.Boolean('Skip Those Already Asked', default=True,
                                 help='Leaves out registrations that already have a request for this template.')
    template_id = fields.Many2one(
        'signr.template', string='Document', required=True, domain="[('model_name', '=', 'em.registration')]")
    registration_ids = fields.Many2many(
        'em.registration', string='Registrations', compute='_compute_registration_ids', store=True, readonly=False)
    registration_count = fields.Integer(compute='_compute_registration_count', string='Number of Registrations')

    @api.depends('event_id', 'audience')
    def _compute_registration_ids(self):
        for wizard in self:
            if not wizard.event_id:
                wizard.registration_ids = wizard.registration_ids
                continue
            domain = [('event_id', '=', wizard.event_id.id), ('state', 'in', ('submitted', 'confirmed'))]
            if wizard.audience != 'all':
                domain.append(('kind', '=', wizard.audience))
            wizard.registration_ids = self.env['em.registration'].search(domain)

    @api.depends('registration_ids')
    def _compute_registration_count(self):
        for wizard in self:
            wizard.registration_count = len(wizard.registration_ids)

    def action_send(self):
        self.ensure_one()
        registrations = self.registration_ids
        registrations.check_access('read')
        Request = self.env['signr.request']
        if self.skip_signed:
            asked = Request.sudo().search([
                ('res_model', '=', 'em.registration'), ('res_id', 'in', registrations.ids),
                ('template_id', '=', self.template_id.id), ('state', 'in', ('draft', 'sent', 'signed'))])
            registrations = registrations.filtered(lambda r: r.id not in asked.mapped('res_id'))
        no_email = registrations.filtered(lambda r: not r.email)
        registrations -= no_email
        if not registrations:
            raise UserError(self.env._('There is nobody to send this to.'))
        requests = Request
        for registration in registrations:
            registration.sudo()._em_set_partner()
            values = Request.new({
                'template_id': self.template_id.id, 'res_model': 'em.registration', 'res_id': registration.id,
                'company_id': registration.company_id.id,
            })
            values._onchange_template_id()
            requests |= Request.create({
                'template_id': self.template_id.id, 'res_model': 'em.registration', 'res_id': registration.id,
                'company_id': registration.company_id.id, 'sign_in_order': values.sign_in_order,
                'email_subject': values.email_subject, 'email_message': values.email_message,
                'expiry_date': values.expiry_date,
                'signer_ids': [Command.create({
                    'sequence': signer.sequence, 'role': signer.role, 'partner_id': signer.partner_id._origin.id,
                }) for signer in values.signer_ids],
            })
        for request in requests:
            request.action_send()
        message = self.env._('%s sign requests sent.', len(requests))
        if no_email:
            message += ' ' + self.env._('No email address: %s.', ', '.join(no_email.mapped('display_name')))
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'type': 'warning' if no_email else 'success', 'message': message, 'sticky': bool(no_email),
                       'next': {'type': 'ir.actions.act_window_close'}},
        }
