import csv
import io
import logging
import time
import traceback

import requests

from odoo import _, api, fields, models
from odoo.exceptions import AccessError
from odoo.fields import Domain
from odoo.tools import split_every

_logger = logging.getLogger(__name__)

# https://ourairports.com/data/ (public domain, updated every night)
AIRPORTS_URL = 'https://davidmegginson.github.io/ourairports-data/airports.csv'
HEADERS = {'User-Agent': 'Odoo', 'Accept': 'text/csv'}
TIMEOUT = (15, 60)  # to connect, and between two pieces of the answer
MAX_BYTES = 100 * 1024 * 1024
ATTEMPTS = 3
RETRY_WAIT = 20  # seconds, longer each time
BATCH = 5000
# A file with fewer airports than this share of ours is taken as incomplete.
MIN_SHARE = 0.8
SAMPLE = 2000
REQUIRED = {
    'id', 'ident', 'type', 'name', 'latitude_deg', 'longitude_deg', 'elevation_ft', 'continent', 'iso_country',
    'iso_region', 'municipality', 'scheduled_service', 'icao_code', 'iata_code', 'gps_code', 'local_code',
    'home_link', 'wikipedia_link', 'keywords',
}


class RetryError(Exception):
    """The call failed in a way that may pass."""


class LoadError(Exception):
    """The answer can't be used."""


class TravelAirport(models.Model):
    _name = 'travel.airport'
    _description = 'Airport'
    _order = 'name, id'
    _rec_names_search = ['iata_code', 'icao_code', 'name', 'municipality']

    source_id = fields.Integer(string='OurAirports ID', required=True, readonly=True, aggregator=None)
    ident = fields.Char(string='Identifier', readonly=True, help='The code OurAirports uses for it.')
    name = fields.Char(string='Airport', required=True, readonly=True)
    active = fields.Boolean(default=True, readonly=True, help='Off when OurAirports no longer lists it.')
    iata_code = fields.Char(string='IATA Code', readonly=True, index=True, help='As on tickets, e.g. MEL.')
    icao_code = fields.Char(string='ICAO Code', readonly=True, index=True, help='E.g. YMML.')
    gps_code = fields.Char(string='GPS Code', readonly=True)
    local_code = fields.Char(string='Local Code', readonly=True)
    airport_type = fields.Char(string='Type', readonly=True)
    scheduled_service = fields.Boolean(string='Airline Flights', readonly=True,
                                       help='Airlines currently fly there on a schedule.')
    municipality = fields.Char(string='City', readonly=True)
    region_code = fields.Char(string='Region Code', readonly=True, help='E.g. AU-VIC.')
    country_code = fields.Char(string='Country Code', readonly=True)
    country_id = fields.Many2one('res.country', string='Country', readonly=True, index=True)
    continent_code = fields.Char(string='Continent Code', readonly=True)
    latitude = fields.Float(string='Latitude', digits=False, readonly=True, aggregator=None)
    longitude = fields.Float(string='Longitude', digits=False, readonly=True, aggregator=None)
    elevation_ft = fields.Integer(string='Elevation (ft)', readonly=True, aggregator=None)
    website = fields.Char(string='Website', readonly=True)
    wikipedia = fields.Char(string='Wikipedia', readonly=True)
    keywords = fields.Char(string='Keywords', readonly=True)

    _source_id_uniq = models.Constraint('unique(source_id)', 'This airport is already listed.')

    @api.depends('name', 'iata_code')
    def _compute_display_name(self):
        for airport in self:
            airport.display_name = (
                '%s (%s)' % (airport.name, airport.iata_code) if airport.iata_code else airport.name)

    def _place(self):
        """City and code, as a place on a booking: Sydney (SYD)."""
        self.ensure_one()
        airport = self.sudo()
        return '%s (%s)' % (airport.municipality or airport.name, airport.iata_code or airport.ident)

    @api.model
    def name_search(self, name='', domain=None, operator='ilike', limit=100):
        """The airport with the code typed comes first: MEL is Melbourne before
        every name with "mel" in it."""
        found = super().name_search(name, domain, operator, limit)
        code = (name or '').strip().upper()
        if operator != 'ilike' or not 3 <= len(code) <= 4:
            return found
        exact = self.search_fetch(
            Domain(domain or Domain.TRUE) & Domain('iata_code' if len(code) == 3 else 'icao_code', '=', code),
            ['display_name'], limit=limit)
        return ([(airport.id, airport.display_name) for airport in exact]
                + [item for item in found if item[0] not in exact.ids])[:limit]

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------
    def action_load_now(self):
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_('Only administrators can load the airports.'))
        self.env.ref('advanced_travel_airports.ir_cron_load_airports').sudo()._trigger()
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'type': 'info', 'message': _(
                'The airports load in the background within a few minutes. Follow it in the API Log.')},
        }

    @api.model
    def _cron_load(self):
        """Download the airports and bring ours in line. A failure is logged, not
        raised, so Odoo never switches the scheduled action off for failing."""
        for attempt in range(1, ATTEMPTS + 1):
            log = self.env['travel.airport.call']._open(
                method='GET', url=AIRPORTS_URL, attempt=attempt,
                request_headers='\n'.join('%s: %s' % header for header in HEADERS.items()))
            log.say('Attempt %s of %s.', attempt, ATTEMPTS)
            retry = False
            try:
                with self.env.cr.savepoint():
                    counts = self._store(self._read_rows(self._download(log), log), log)
            except Exception as e:
                retry = isinstance(e, RetryError) and attempt < ATTEMPTS
                _logger.warning('Loading the airports failed', exc_info=True)
                log.say('%s: %s', type(e).__name__, e)
                expected = isinstance(e, (RetryError, LoadError))
                log.close('failed', error=str(e) if expected else traceback.format_exc())
            else:
                log.close('success', **counts)
                return True
            if not retry:
                return False
            time.sleep(RETRY_WAIT * attempt)

    def _download(self, log):
        log.say('GET %s, timeouts %s s to connect and %s s to read.', AIRPORTS_URL, *TIMEOUT)
        try:
            with requests.get(AIRPORTS_URL, headers=HEADERS, timeout=TIMEOUT, stream=True) as response:
                for step in response.history:
                    log.say('Redirected: HTTP %s from %s.', step.status_code, step.url)
                log.say('HTTP %s %s from %s, headers after %.2f s.', response.status_code, response.reason,
                        response.url, response.elapsed.total_seconds())
                chunks, size = [], 0
                for chunk in response.iter_content(256 * 1024):
                    chunks.append(chunk)
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise LoadError('The answer is larger than %s bytes.' % MAX_BYTES)
        except requests.RequestException as e:
            raise RetryError('The API could not be reached or stopped answering: %s' % e) from e
        body = b''.join(chunks)
        log.say('Received %s bytes.', size)
        log.save(
            status_code=response.status_code, response_size=size,
            response_headers='\n'.join('%s: %s' % header for header in response.headers.items()),
            # PostgreSQL can't store NUL.
            response_start=body[:SAMPLE].decode('utf-8', 'replace').replace('\x00', ''))
        if response.status_code == 429 or response.status_code >= 500:
            raise RetryError('The API answered HTTP %s.' % response.status_code)
        if response.status_code != 200:
            raise LoadError('The API answered HTTP %s.' % response.status_code)
        return body

    def _read_rows(self, body, log):
        """``{OurAirports ID: values}`` and the number of rows and skipped rows."""
        try:
            reader = csv.DictReader(io.StringIO(body.decode('utf-8-sig'), newline=''))
            missing = REQUIRED - set(reader.fieldnames or [])
            if missing:
                raise LoadError('The file misses these columns: %s.' % ', '.join(sorted(missing)))
            log.say('Columns: %s.', ', '.join(reader.fieldnames))
            countries = {country.code: country.id for country in self.env['res.country'].search([])}
            airports, read, skipped, unknown = {}, 0, 0, set()
            for row in reader:
                read += 1
                try:
                    values = self._row_values(row, countries)
                except (TypeError, ValueError) as e:
                    skipped += 1
                    log.say('Skipped line %s (%s): %s.', reader.line_num, row.get('ident'), e)
                    continue
                if values['country_code'] and not values['country_id']:
                    unknown.add(values['country_code'])
                airports[values['source_id']] = values
        except (UnicodeDecodeError, csv.Error) as e:
            raise LoadError('The file is not a readable CSV: %s' % e) from e
        log.say('Read %s rows: %s airports, %s skipped, %s with an IATA code.', read, len(airports), skipped,
                sum(bool(values['iata_code']) for values in airports.values()))
        if unknown:
            log.say('Country codes Odoo does not have: %s.', ', '.join(sorted(unknown)))
        return airports, read, skipped

    @api.model
    def _row_values(self, row, countries):
        def text(name):
            return (row[name] or '').strip().replace('\x00', '') or False

        if not text('name'):
            raise ValueError('it has no name')
        return {
            'source_id': int(row['id']), 'ident': text('ident'), 'name': text('name'), 'active': True,
            'iata_code': text('iata_code'), 'icao_code': text('icao_code'), 'gps_code': text('gps_code'),
            'local_code': text('local_code'),
            'airport_type': (text('type') or '').replace('_', ' ').capitalize() or False,
            'scheduled_service': text('scheduled_service') in ('yes', '1'), 'municipality': text('municipality'),
            'region_code': text('iso_region'), 'country_code': text('iso_country'),
            'country_id': countries.get(text('iso_country'), False), 'continent_code': text('continent'),
            'latitude': float(text('latitude_deg') or 0), 'longitude': float(text('longitude_deg') or 0),
            'elevation_ft': int(float(text('elevation_ft') or 0)), 'website': text('home_link'),
            'wikipedia': text('wikipedia_link'), 'keywords': text('keywords'),
        }

    def _store(self, rows, log):
        airports, read, skipped = rows
        Airport = self.sudo().with_context(active_test=False)
        ours = {values['source_id']: values for values in Airport.search([]).read(
            list(self._row_fields()), load=False)}
        listed = sum(values['active'] for values in ours.values())
        log.say('Odoo has %s airports, %s of them active.', len(ours), listed)
        if not airports or len(airports) < listed * MIN_SHARE:
            raise LoadError('The file has %s airports and Odoo %s: it looks incomplete, so nothing was changed.' % (
                len(airports), listed))
        new = [values for source_id, values in airports.items() if source_id not in ours]
        for number, batch in enumerate(split_every(BATCH, new, list), 1):
            Airport.create(batch)
            log.say('Added batch %s: %s airports.', number, len(batch))
            Airport.env.flush_all()
            Airport.env.invalidate_all()
        updated = 0
        for source_id, values in airports.items():
            old = ours.get(source_id)
            changes = {name: value for name, value in values.items() if old[name] != value} if old else {}
            if changes:
                updated += 1
                Airport.browse(old['id']).write(changes)
                log.say('Updated %s (%s): %s.', values['name'], values['ident'], ', '.join(
                    '%s from %r to %r' % (name, old[name], value) for name, value in changes.items()))
        gone = [values for source_id, values in ours.items() if values['active'] and source_id not in airports]
        Airport.browse([values['id'] for values in gone]).write({'active': False})
        for values in gone:
            log.say('Archived %s (%s): no longer listed.', values['name'], values['ident'])
        Airport.env.flush_all()
        return {'rows_read': read, 'rows_skipped': skipped, 'rows_created': len(new), 'rows_updated': updated,
                'rows_archived': len(gone)}

    @api.model
    def _row_fields(self):
        return self._row_values(dict.fromkeys(REQUIRED, '0'), {}).keys()
