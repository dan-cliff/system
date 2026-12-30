import base64

import requests

from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError

# https://developer.sabre.com/guides/travel-agency/reference/environments
SABRE_HOSTS = {
    'test': 'https://api.cert.platform.sabre.com',
    'production': 'https://api.platform.sabre.com',
}
TIMEOUT = 30


def _b64(text):
    return base64.b64encode(text.encode()).decode()


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    travel_admin_self_approval = fields.Boolean(related='company_id.travel_admin_self_approval', readonly=False)
    travel_portal_requests = fields.Boolean(related='company_id.travel_portal_requests', readonly=False)
    travel_price_rise_percent = fields.Float(related='company_id.travel_price_rise_percent', readonly=False)
    travel_presence = fields.Boolean(related='company_id.travel_presence', readonly=False)

    # Sabre: one account for the database, stored as system parameters, which
    # only system administrators can read.
    sabre_environment = fields.Selection(
        [('test', 'Test'), ('production', 'Production')], string='Environment', default='test',
        config_parameter='advanced_travel.sabre_environment')
    sabre_user = fields.Char(string='User ID (EPR)', config_parameter='advanced_travel.sabre_user')
    sabre_password = fields.Char(string='Password', config_parameter='advanced_travel.sabre_password')
    sabre_pcc = fields.Char(string='Agency Code (PCC)', config_parameter='advanced_travel.sabre_pcc')
    sabre_domain = fields.Char(string='Domain', default='AA', config_parameter='advanced_travel.sabre_domain')
    sabre_client_id = fields.Char(string='Client ID', config_parameter='advanced_travel.sabre_client_id')
    sabre_client_secret = fields.Char(string='Client Secret', config_parameter='advanced_travel.sabre_client_secret')

    def _sabre_token_request(self):
        """The sign-in request: Create Access Token v3 when Sabre supplied a client
        ID and secret, else v2.
        https://developer.sabre.com/guides/travel-agency/how-to/get-token"""
        self.ensure_one()
        user, pcc, domain = self.sabre_user, self.sabre_pcc, self.sabre_domain or 'AA'
        if self.sabre_client_id and self.sabre_client_secret:
            version, credentials = 'v3', '%s:%s' % (self.sabre_client_id, self.sabre_client_secret)
            data = {'grant_type': 'password', 'username': '%s-%s-%s' % (user, pcc, domain),
                    'password': self.sabre_password}
        else:
            version = 'v2'
            credentials = '%s:%s' % (_b64('V1:%s:%s:%s' % (user, pcc, domain)), _b64(self.sabre_password))
            data = {'grant_type': 'client_credentials'}
        return {
            'url': '%s/%s/auth/token' % (SABRE_HOSTS[self.sabre_environment or 'test'], version),
            'headers': {'Authorization': 'Basic %s' % _b64(credentials)}, 'data': data,
        }

    def action_test_sabre(self):
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_('Only system administrators can test the Sabre connection.'))
        if not (self.sabre_user and self.sabre_password and self.sabre_pcc):
            raise UserError(_('Enter the User ID, password and agency code from Sabre first.'))
        try:
            response = requests.post(timeout=TIMEOUT, allow_redirects=False, **self._sabre_token_request())
        except requests.RequestException:
            raise UserError(_('Sabre could not be reached. Try again later.')) from None
        try:
            answer = response.json()
        except ValueError:
            answer = {}
        if not isinstance(answer, dict):
            answer = {}
        if response.status_code != 200 or not answer.get('access_token'):
            raise UserError(_('Sabre refused the sign-in (%(status)s): %(reason)s', status=response.status_code,
                              reason=answer.get('error_description') or answer.get('error') or _('no reason given')))
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'type': 'success', 'message': _('Sabre accepted the credentials.')},
        }
