# Copyright 2026 Cliff's Country Crafts
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl.html).

{
    "name": "POS Employee Badge Camera Login",
    "version": "19.0.1.0.0",
    "category": "Sales/Point of Sale",
    "summary": "Sign in to the POS by scanning your employee badge with the camera",
    "description": """
POS Employee Badge Camera Login
===============================
With employee login (pos_hr), the POS login screen has a barcode button
next to the PIN field, but in Odoo 19 it does nothing. This module makes
it open the device's camera: hold your employee badge (its QR code or
barcode) up to the camera and you are signed in as that employee,
without typing a PIN: the badge stands in for the PIN. Only employees
who can use this register are accepted.

The camera faces the user on tablets and touchscreens (so the badge can
be held up to the screen) and faces away on phones.

Installed automatically with POS HR.
""",
    "author": "Cliff's Country Crafts",
    "website": "https://github.com/dan-cliff/system",
    "license": "LGPL-3",
    "depends": ["pos_hr"],
    "assets": {
        "point_of_sale._assets_pos": [
            "pos_hr_camera_login/static/src/**/*",
        ],
    },
    "installable": True,
    "auto_install": True,
    "application": False,
}
