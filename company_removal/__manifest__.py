{
    'name': 'Company Removal',
    'version': '19.0.1.0.0',
    'category': 'Administration',
    'summary': 'Archive or permanently delete a company together with everything that belongs to it',
    'description': """
Adds **Archive Company**, **Restore Company** and **Delete Company** to the
company form (Settings > Users & Companies > Companies).

Both start with a preview of what will happen, app by app, and only run once
the company's name has been typed in.

* **Archive** archives the company, its branches and every record that belongs
  to them. Users move to another of their companies, or are archived when they
  have none left. *Restore Company* brings back exactly what was archived.
* **Delete** permanently deletes them. Records other companies still use (e.g.
  a shared contact or product) are kept, archived and no longer tied to a
  company. If another company's records can't do without something that would
  be deleted, nothing is deleted and those records are listed.

What belongs to a company is read from the database's own links between
records, so every installed app is covered, including ones added later. It all
runs as one transaction: it either completes or changes nothing.

Every removal is logged in Settings > Users & Companies > Company Removals.
""",
    'author': "Cliff's Country Crafts",
    'depends': ['base', 'web', 'mail'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/res_lang_data.xml',
        'wizard/company_removal_wizard_views.xml',
        'views/company_removal_log_views.xml',
        'views/res_company_views.xml',
    ],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
