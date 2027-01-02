# -*- coding: utf-8 -*-
{
    'name': 'Embroidery Jobbing',
    'version': '19.0.1.4.0',
    'category': 'Manufacturing/Embroidery',
    'summary': 'Embroidery work orders, a .pes design library with digitising from artwork and name templates, '
               'thread products and machine management with live stitch-out progress',
    'description': """
        Embroidery Jobbing

        - Machines: any number of embroidery machines (Brother PR1060W and others),
          with their hoops, speed and live status
        - Designs: a library of Brother .pes files - stitch count, colours, size
          and a stitch preview are read from the file
        - Digitising: upload a PNG, JPG or SVG picture and it is turned into a
          .pes design, its colours matched to your thread products
        - Name templates: designs with text fields, stitched with the letters of
          Embrilliance .bx fonts - type a name on a design made from the
          template and its .pes file is rebuilt with the name in place
        - Threads: product categories that include threads give their products
          an Advanced Details tab with the thread's manufacturer, name, colour
          and type
        - Jobs: work orders for the customer, product, placement, hoop, stabiliser
          and design, sent straight to a machine one piece at a time
        - Progress monitor: each stitch out shows its progress, current colour,
          ETA to completion and any errors the machine reported
        - Embroidery Bridge Node (IoT Interfaces): a Raspberry Pi beside the
          machines that collects the jobs from Odoo, delivers the files and
          reports progress back
        - Status boards: full-screen machine status pages for a TV on the
          wall, shown by an Embroidery Wall Display Node, with their machines,
          content and layout set in Odoo
        - Both Node programs ship with the module and update over the air
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['base', 'mail', 'product', 'iot_interfaces'],
    'data': [
        'security/embroidery_security.xml',
        'security/ir.model.access.csv',
        'data/res_lang_data.xml',
        'data/embroidery_sequence_data.xml',
        'data/embroidery_options_data.xml',
        'data/embroidery_thread_type_data.xml',
        'data/iot_program_data.xml',
        'wizard/embroidery_stitchout_error_wizard_views.xml',
        'views/embroidery_options_views.xml',
        'views/embroidery_thread_type_views.xml',
        'views/embroidery_font_views.xml',
        'views/product_views.xml',
        'views/embroidery_machine_views.xml',
        'views/embroidery_design_views.xml',
        'views/embroidery_stitchout_views.xml',
        'views/embroidery_job_views.xml',
        'views/embroidery_status_board_views.xml',
        'views/embroidery_status_page_templates.xml',
        'views/iot_node_views.xml',
        'views/embroidery_menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'embroidery_jobbing/static/src/progress_monitor/*',
            'embroidery_jobbing/static/src/hex_colour_field/*',
        ],
    },
    'application': True,
    'installable': True,
    'license': 'LGPL-3',
}
