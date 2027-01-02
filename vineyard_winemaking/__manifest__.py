{
    'name': 'Vineyard - Winemaking',
    'version': '19.0.1.0.0',
    'category': 'Agriculture',
    'summary': 'Recipe book, wine batches, cellar and bottling, through Manufacturing',
    'description': """
        Installs automatically when Vineyard, Inventory (advanced_inventory) and
        Manufacturing (advanced_manufacturing) are installed. Adds Vineyard ›
        Winery:

        - Recipe Book: custom recipes for blended, infused and fortified (port
          style) wines: base wines, spirits and ingredients, and the method step
          by step. The volume and estimated alcohol are worked out, recipes keep
          their versions, scale to any volume and print as a recipe card
        - Wines: each wine of a vintage, with its label details (alcohol,
          standard drinks), packaging, price and allocations per sales channel
        - Wine Batches: made from picks of grapes, other batches and
          ingredients. Making and bottling a batch creates manufacturing orders
          that take exactly those lots; finish them here, in Manufacturing or in
          the Work Centre app (recipe steps with a work centre become work
          orders)
        - Cellar: vessels with their capacity, vessel history, winemaking
          stages, and ferment and cellar readings
        - Origin: every batch and bottle lot shows the varieties, vintages and
          blocks it came from, through every blend

        Making, bottling and cancelling need the "Wine Batches: Make and
        Bottle" permission.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['vineyard_inventory', 'advanced_manufacturing'],
    'data': [
        'security/vineyard_winemaking_security.xml',
        'security/ir.model.access.csv',
        'data/vineyard_winemaking_data.xml',
        'report/vineyard_recipe_report.xml',
        'views/wine_option_views.xml',
        'views/vineyard_recipe_views.xml',
        'views/vineyard_wine_views.xml',
        'views/vineyard_wine_batch_views.xml',
        'views/stock_views.xml',
        'views/res_config_settings_views.xml',
        'views/vineyard_winemaking_menus.xml',
        'wizard/vineyard_wizard_views.xml',
    ],
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
