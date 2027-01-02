{
    'name': 'Vineyard',
    'version': '19.0.1.0.0',
    'category': 'Agriculture',
    'summary': 'Vineyards, blocks, plantings, field inspections, ripeness samples and harvests',
    'description': """
        Vineyard

        Runs the vineyard from planning the first block to picking its grapes:

        - Vineyards divided into blocks, with variety, clone, rootstock, soil,
          trellis, irrigation and rows. A block's area and spacings give the
          number of vines it holds, so blocks can be planned before planting
        - Plantings: new vines, replants and losses, planned and done; each
          block's vine count and year planted come from them
        - Inspections: growth stage (E-L system), vine condition and findings
          (pests, diseases, nutrition, damage) with severity and photos
        - Observations: anything noticed between inspections, with photos
        - Ripeness Samples: sugar (Brix and Baumé), pH, acid and YAN, graphed
          per block to help choose when to harvest
        - Harvests per block and vintage: every weighed pick gets its own
          number, and the yield per hectare is worked out

        Works on its own. Add-ons install automatically with other apps:
        vineyard_inventory (grape lots in Inventory), vineyard_winemaking (wine
        batches, recipe book and bottling with Manufacturing), vineyard_sale,
        vineyard_pos and vineyard_website_sale (resellers, cellar door and
        online), advanced_actions_vineyard (follow-ups in Actions) and
        vineyard_permission (standard roles).
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['base_setup', 'mail', 'hr', 'web_year_date'],
    'data': [
        'security/vineyard_security.xml',
        'security/ir.model.access.csv',
        'data/res_lang_data.xml',
        'data/vineyard_sequence_data.xml',
        'data/vineyard_option_data.xml',
        'views/vineyard_option_views.xml',
        'views/vineyard_block_views.xml',
        'views/vineyard_vineyard_views.xml',
        'views/vineyard_planting_views.xml',
        'views/vineyard_inspection_views.xml',
        'views/vineyard_observation_views.xml',
        'views/vineyard_sample_views.xml',
        'views/vineyard_harvest_views.xml',
        'views/res_config_settings_views.xml',
        'views/vineyard_menus.xml',
    ],
    'application': True,
    'installable': True,
    'license': 'LGPL-3',
}
