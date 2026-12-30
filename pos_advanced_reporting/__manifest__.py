# Copyright 2026 Cliff's Country Crafts
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl.html).

{
    "name": "POS Advanced Reporting",
    "version": "19.0.1.0.0",
    "category": "Sales/Point of Sale",
    "summary": "View the current session's reports in pop-ups inside the POS",
    "description": """
POS Advanced Reporting
======================
Lets cashiers run reports for the POS session they are working in
without leaving the till - handy when the POS runs as an installed web
app, where opening a PDF or the backend takes over the screen.

Users with the "POS Advanced Reporting" permission get a "Reports"
button in the POS Actions menu (the "..." button on the product screen).
It asks which report to run and shows it in a pop-up over the POS:

- Orders: every order in the session, plus sales by product.
- Sales Details: the standard Sales Details report, from the session's
  opening time until now, for this POS.
- Session Report: the standard Session Report for this session.

Each report pop-up can be printed (with the browser's print dialog) or
downloaded as a PDF, and closed to carry on selling.

With employee login (pos_hr), POS Advanced Reporting - Employees
(installed automatically) checks the permission of the user linked to
the logged-in cashier employee instead of the user who opened the POS.
""",
    "author": "Cliff's Country Crafts",
    "website": "https://github.com/dan-cliff/system",
    "license": "LGPL-3",
    "depends": ["point_of_sale"],
    "data": [
        "security/pos_advanced_reporting_security.xml",
        "report/orders_report.xml",
    ],
    "assets": {
        "point_of_sale._assets_pos": [
            "pos_advanced_reporting/static/src/**/*",
        ],
    },
    "installable": True,
    "application": False,
}
