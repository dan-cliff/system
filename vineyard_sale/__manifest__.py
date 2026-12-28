{
    'name': 'Vineyard - Sales',
    'version': '19.0.1.0.0',
    'category': 'Agriculture',
    'summary': 'Sell wine to resellers and direct, counted against each channel\'s allocation',
    'description': """
        Installs automatically when Vineyard - Winemaking and Sales are installed.
        Adds Vineyard › Sales:

        - Resellers: customers marked as wine resellers, with their liquor
          licence number. Give them their own pricelist as in Sales
        - Wine Orders: every sales order with wine on it, by sales channel
          (Resellers, or Direct Orders; the eCommerce add-on adds Online)
        - Confirmed orders count against the wine's allocation for their
          channel, and orders show a warning when they go over it or when a
          reseller has no liquor licence number
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['vineyard_winemaking', 'sale_management'],
    'data': [
        'views/res_partner_views.xml',
        'views/sale_order_views.xml',
        'views/vineyard_sale_menus.xml',
    ],
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
