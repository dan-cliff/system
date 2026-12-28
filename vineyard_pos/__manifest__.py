{
    'name': 'Vineyard - Cellar Door',
    'version': '19.0.1.0.0',
    'category': 'Agriculture',
    'summary': 'Sell wine at the cellar door with Point of Sale',
    'description': """
        Installs automatically when Vineyard - Winemaking and Point of Sale are
        installed.

        - Wines get a Sell at Cellar Door switch, which offers their bottles in
          Point of Sale
        - Bottles sold (less refunds) count against the wine's Cellar Door
          allocation. Sales orders settled at the till stay with their own
          channel, so they are not counted twice
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['vineyard_winemaking', 'point_of_sale'],
    'data': [
        'views/vineyard_wine_views.xml',
    ],
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
