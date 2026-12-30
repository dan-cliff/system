import logging
import time

from odoo import api, fields, models

_logger = logging.getLogger(__name__)
STAMP = '%d/%m/%Y %H:%M:%S UTC'


class TravelAirportCall(models.Model):
    """One call to the airport API, and what was done with its answer."""
    _name = 'travel.airport.call'
    _description = 'Airport API Call'
    _order = 'id desc'

    started_at = fields.Datetime(string='Started', required=True, readonly=True)
    finished_at = fields.Datetime(string='Finished', readonly=True)
    duration = fields.Float(string='Duration (s)', digits=(16, 2), readonly=True, aggregator='avg')
    attempt = fields.Integer(string='Attempt', readonly=True, aggregator=None)
    state = fields.Selection(
        [('running', 'Running'), ('success', 'Succeeded'), ('failed', 'Failed')],
        string='Result', required=True, readonly=True, default='running')
    method = fields.Char(string='Method', readonly=True)
    url = fields.Char(string='URL', readonly=True)
    request_headers = fields.Text(string='Request Headers', readonly=True)
    status_code = fields.Integer(string='HTTP Status', readonly=True, aggregator=None)
    response_headers = fields.Text(string='Response Headers', readonly=True)
    response_size = fields.Integer(string='Response Size (bytes)', readonly=True)
    response_start = fields.Text(string='Start of the Response', readonly=True)
    rows_read = fields.Integer(string='Rows Read', readonly=True)
    rows_created = fields.Integer(string='Added', readonly=True)
    rows_updated = fields.Integer(string='Updated', readonly=True)
    rows_archived = fields.Integer(string='Archived', readonly=True)
    rows_skipped = fields.Integer(string='Skipped', readonly=True)
    error = fields.Text(string='Error', readonly=True)
    details = fields.Text(string='Steps', readonly=True)

    @api.depends('started_at')
    @api.depends_context('tz')
    def _compute_display_name(self):
        for call in self:
            call.display_name = call.started_at and fields.Datetime.context_timestamp(
                call, call.started_at).strftime('%d/%m/%Y %H:%M:%S')

    def _open(self, **values):
        return CallLog(self.env, values)


class CallLog:
    """Writes a ``travel.airport.call`` as the call goes on, in transactions of
    its own, so the log is kept when the load fails and is rolled back."""

    def __init__(self, env, values):
        self.env = env
        self.clock = time.monotonic()
        self.lines, self.values = [], {}
        with self._calls() as calls:
            # Nothing else loads airports now: these were stopped half way.
            calls.search([('state', '=', 'running')]).write({
                'state': 'failed', 'error': 'Stopped before it finished, e.g. by a restart of the server.'})
            self.id = calls.create({'started_at': fields.Datetime.now(), **values}).id

    def _calls(self):
        return _own_transaction(self.env)

    def say(self, message, *args):
        text = message % args if args else message
        _logger.info('Airport API call %s: %s', self.id, text)
        self.lines.append('%s  %s' % (fields.Datetime.now().strftime(STAMP), text))

    def save(self, **values):
        self.values.update(values)
        with self._calls() as calls:
            calls.browse(self.id).write({**self.values, 'details': '\n'.join(self.lines)})

    def close(self, state, **values):
        duration = time.monotonic() - self.clock
        self.say('%s after %.2f seconds.', 'Succeeded' if state == 'success' else 'Failed', duration)
        self.save(state=state, finished_at=fields.Datetime.now(), duration=duration, **values)


class _own_transaction:
    def __init__(self, env):
        self.env = env

    def __enter__(self):
        self.cr = self.env.registry.cursor()
        self.cr.__enter__()
        return self.env(cr=self.cr, su=True)['travel.airport.call']

    def __exit__(self, *exc):
        return self.cr.__exit__(*exc)
