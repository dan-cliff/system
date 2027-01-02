{
    'name': 'Vineyard - Online Store',
    'version': '19.0.1.0.0',
    'category': 'Agriculture',
    'summary': 'Sell wine online, with an age check at checkout',
    'description': """
        Installs automatically when Vineyard - Sales and eCommerce are installed.

        - Wines get a Sell Online switch, which publishes their bottles in the
          online store
        - Orders from the website count against the wine's Online allocation
        - Age check: before checking out with wine in the cart, customers
          confirm they are 18 or over. The page shows the liquor licence number
          from Settings › Vineyard, and the order keeps when it was confirmed.
          Nothing can be paid without it, and express checkout is not offered
          until it is done
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['vineyard_sale', 'website_sale'],
    'data': [
        'views/vineyard_wine_views.xml',
        'views/sale_order_views.xml',
        'views/res_config_settings_views.xml',
        'views/templates.xml',
    ],
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
