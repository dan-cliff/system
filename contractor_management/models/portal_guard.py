from odoo.exceptions import AccessError


def check_portal_values(env, model, vals, allowed):
    """Portal users (contractor managers) may only change ``allowed`` fields;
    everything else (status, Responsible, compliance, ...) stays ours."""
    if env.su or not env.user.share:
        return
    forbidden = set(vals) - set(allowed)
    if forbidden:
        raise AccessError(env._(
            'You cannot change %(fields)s of %(model)s from the portal.',
            fields=', '.join(sorted(forbidden)), model=env[model]._description))
