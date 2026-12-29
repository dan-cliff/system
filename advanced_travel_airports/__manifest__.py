{
    'name': 'Travel - Airports',
    'version': '19.0.1.0.1',
    'category': 'Human Resources/Travel',
    'summary': 'The airports of the world and their codes, refreshed every night',
    'description': """
Travel - Airports (advanced_travel_airports)
============================================
* Airports: name, IATA and ICAO codes, type, city, country and position of every
  airport OurAirports lists (https://ourairports.com/data/, public domain).
* A scheduled action downloads the list every night and adds, updates or
  archives what changed. A file that looks incomplete changes nothing.
* API Log: every call to OurAirports with its request, response, timing, result
  and each step taken, also in the server log. A failed call is retried twice,
  and each try is its own entry.
* Trips get a Destination Airport, limited to those in the destination country
  with an IATA code. Flight bookings pick their From and Destination Airport the
  same way, instead of typing the places.
* The Airports menu and the API Log are for system administrators only, under
  Travel > Configuration and Settings > Airports.
""",
    'author': "Cliff's Country Crafts",
    'license': 'LGPL-3',
    'depends': ['advanced_travel'],
    'external_dependencies': {'python': ['requests']},
    'data': [
        'security/ir.model.access.csv',
        'data/airport_cron_data.xml',
        'views/travel_airport_views.xml',
        'views/travel_trip_views.xml',
    ],
    'auto_install': True,
    'installable': True,
}
