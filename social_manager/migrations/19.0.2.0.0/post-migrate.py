"""19.0.2.0.0: app-wide permission per record type.

The "User" level became the technical base group: on its own it opens nothing. Users
keep every permission they hold on a Platform or Page / Channel, but two things used to
come with "User" itself, so everyone who has it now gets them as permissions of their own:

- create, view and edit every Special Event / Release,
- view every Monetisation Invoice.
"""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {'active_test': False})
    users = env.ref('social_manager.group_social_user').all_user_ids.filtered(lambda user: not user.share)
    # Administrators have every permission already.
    users -= env.ref('social_manager.group_social_manager').all_user_ids
    if not users:
        return
    for xmlid in ('social_manager.group_social_event_edit_all', 'social_manager.group_social_invoice_view_all'):
        env.ref(xmlid).write({'user_ids': [(4, user.id) for user in users]})
