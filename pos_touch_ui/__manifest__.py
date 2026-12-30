# Copyright 2026 Cliff's Country Crafts
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl.html).

{
    "name": "Point of Sale - Touch Interface",
    "version": "19.0.1.1.0",
    "category": "Sales/Point of Sale",
    "summary": "A modern, touchscreen-first look for the Point of Sale",
    "description": """
Point of Sale - Touch Interface
===============================
Restyles the Point of Sale till for touchscreens, in our house style
(the palette, rounded corners and soft shading of our app icons). It
changes how the till looks, not what it does: every screen, button and
workflow of the standard Point of Sale (and of the modules that extend
it) stays where it is and works as before.

- Large touch targets everywhere: buttons, keypad keys, product and
  category tiles, order lines, payment methods, menus, lists and
  pop-ups are at least 48 px tall, with space between them.
- Clear press feedback in place of hover effects, no double-tap zoom
  and no text selection while tapping.
- Product and category tiles as rounded cards with soft shadows; the
  selected order line, order tab and payment line are marked in violet.
- Payment and Validate buttons in teal, Cancel/Delete in coral.
- Bigger, rounded keypads (numbers, payment and pop-ups) and form
  fields sized so touch keyboards don't zoom the page.
- The Point of Sale app gets our illustrated icon on the home screen.
- Receipt dates are printed as dd/mm/yyyy, whatever the browser's
  language, and the lock screen shows the date as dd/mm/yyyy.

Installed automatically with the Point of Sale. Uninstall it to return
to the standard look.
""",
    "author": "Cliff's Country Crafts",
    "website": "https://github.com/dan-cliff/system",
    "license": "LGPL-3",
    "depends": ["point_of_sale"],
    "data": [
        "data/menu_icons.xml",
    ],
    "assets": {
        "point_of_sale._assets_pos": [
            # Order matters: the palette defines the variables the others use.
            "pos_touch_ui/static/src/scss/touch_palette.scss",
            "pos_touch_ui/static/src/scss/touch_base.scss",
            "pos_touch_ui/static/src/scss/touch_navbar.scss",
            "pos_touch_ui/static/src/scss/touch_product_screen.scss",
            "pos_touch_ui/static/src/scss/touch_payment_screen.scss",
            "pos_touch_ui/static/src/scss/touch_screens.scss",
            "pos_touch_ui/static/src/js/**/*",
            "pos_touch_ui/static/src/xml/**/*",
        ],
    },
    "installable": True,
    "auto_install": True,
    "uninstall_hook": "uninstall_hook",
    "application": False,
}
