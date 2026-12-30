# Copyright 2026 Cliff's Country Crafts
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl.html).

{
    "name": "POS Customer Display Link Fix",
    "version": "19.0.1.0.0",
    "category": "Sales/Point of Sale",
    "summary": "Open the customer display on the same address as the POS",
    "description": """
POS Customer Display Link Fix
=============================
The POS builds the customer display link (the "This device" button and
the QR code in the burger menu's Customer Display pop-up) from the
point of sale's "base URL". With the Website app installed that is the
domain of the company's website, not the address the POS is running
on, so on a system whose website lives on another domain the customer
display opens a "not found" page.

This module builds the link from the address the POS is actually open
on, so the customer display always opens on the same Odoo, for this
device or for another device scanning the QR code.

Installed automatically with the Point of Sale.
""",
    "author": "Cliff's Country Crafts",
    "website": "https://github.com/dan-cliff/system",
    "license": "LGPL-3",
    "depends": ["point_of_sale"],
    "assets": {
        "point_of_sale._assets_pos": [
            "pos_customer_display_link/static/src/**/*",
        ],
    },
    "installable": True,
    "auto_install": True,
    "application": False,
}
