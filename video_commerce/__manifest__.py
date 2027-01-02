{
    'name': 'Shop the Video',
    'version': '19.0.1.0.0',
    'category': 'Marketing/Video Production',
    'summary': 'Link products to your YouTube videos, with tracked links and discount codes that show '
               'what each video sells',
    'description': """
Shop the Video
==============
Connects YouTube videos (from Video Production, or any video already online) to
the shop:

* Products featured in each video, with the time they appear.
* A short tracked link for the video and for each of its products. Links keep
  working when a product is taken off the shop: they lead to the video's page,
  or to the shop once the video is archived.
* A page on the website with the video, its products and its discount code, and
  the video on the product pages of the products in it.
* A block of links for the YouTube description, copied by hand or added to the
  video's metadata in Video Production. Updating it replaces the old block and
  leaves the rest of the description alone.
* A discount code per video, for the whole order or the video's products only.
* Shop orders follow the last video link clicked (within the number of days in
  Settings), or the video whose discount code was used, which always wins.
  Salespeople can also choose the video on a sales order.
* Results per video: clicks, orders, sales, cost of goods, production cost,
  other income and the net result.
* Shop the Video - Social Manager (installs automatically) adds the ad revenue
  imported from YouTube and updates descriptions on YouTube.
* Access follows the standard permissions, plus one to create discount codes.
""",
    'author': "Cliff's Country Crafts",
    'license': 'LGPL-3',
    'depends': ['video_production', 'website_sale_loyalty', 'hr'],
    'data': [
        'security/video_commerce_security.xml',
        'security/ir.model.access.csv',
        'data/res_lang_data.xml',
        'views/video_commerce_views.xml',
        'views/sale_order_views.xml',
        'views/res_config_settings_views.xml',
        'views/website_templates.xml',
        'views/video_commerce_menus.xml',
    ],
    'installable': True,
    'application': True,
}
