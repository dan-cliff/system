{
    'name': "Events - Invoicing",
    'version': '19.0.1.0.0',
    'category': 'Marketing/Events',
    'summary': "Invoice event registrations",
    'description': """
        Switched on in Settings > Events > Integrations.

        - Raise an invoice for a registration (or several from the list), for
          vendors who don't pay online. It stays linked to the registration.
        - Invoices of online orders are linked as well.
        - The registration shows whether it is invoiced and paid; the event lists
          its invoices.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['event_management', 'advanced_accounting'],
    'data': [
        'views/em_event_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
