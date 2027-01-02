{
    'name': 'Vineyard - Inventory',
    'version': '19.0.1.0.0',
    'category': 'Agriculture',
    'summary': 'Harvested grapes go into stock, one traceable lot per pick',
    'description': """
        Installs automatically when both Vineyard and Inventory
        (advanced_inventory) are installed.

        - Completing a harvest receives its picks into stock in kg, each as its
          own lot named after the pick (e.g. 27-HV-B1-0001)
        - Each grape variety has a grape product, created the first time its
          grapes are received
        - Settings › Vineyard: where grapes are received, and whether that
          happens when a harvest is completed or with a button
        - Grape grades say whether their picks go into stock (Reject doesn't)
        - Reopening a harvest takes its grapes back out of stock, as long as
          none have been used
        - Lots show the harvest, block and vintage they came from
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['vineyard_management', 'advanced_inventory'],
    'data': [
        'data/vineyard_inventory_data.xml',
        'views/vineyard_option_views.xml',
        'views/vineyard_harvest_views.xml',
        'views/stock_lot_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
