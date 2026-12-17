{
    'name': 'Contractor Management',
    'version': '19.0.1.0.0',
    'category': 'Services/Contractors',
    'summary': 'Onboard contractor companies and their workers, and keep their documents in date',
    'description': """
Contractor Management (contractor_management)
=============================================
* Contractor Companies: the businesses that work for us, with the services
  they provide, a Responsible on our side, an onboarding status (New,
  Onboarding, Approved, Suspended) and a Compliant flag.
* Contractor Workers: the people of each company, with their role or trade
  and emergency contact.
* Documents: each Document Type (Configuration) is required from the
  companies that provide one of its services, or from every company. Adding
  or changing a company's services assigns the missing documents
  automatically; "Add Document" assigns one by hand. Documents are
  submitted, reviewed (approve / reject), expire and are renewed; the
  Responsible is reminded before they expire.

Contractor portal: "Grant Portal Access" on a worker gives them a free
portal login. Contractor Managers (ticked on the worker) manage their
company's business details, workers and documents at /my/contractor;
Contractor Workers see their own details (and, with the Learning
integration, upload their own licences and qualifications and complete
their own inductions).

Integrations (Settings > Contractor Management > Integrations): each app
switched on installs a small integration module that puts a Contractor
Company field in the Organisation section of the app's records and a smart
button on the Contractor Company form. Only installed apps are offered.
Training is done through the Learning integration.

Permissions per CLAUDE.md: per-model privileges on Companies, Workers and
Documents, Approve Companies and Review Documents workflow privileges and
the Contractor Management Administrator; standard roles ship in
contractor_management_permission.
""",
    'author': "Cliff's Country Crafts",
    'license': 'LGPL-3',
    'depends': ['mail', 'base_setup', 'hr', 'portal'],
    'data': [
        'security/contractor_management_security.xml',
        'security/contractor_portal_security.xml',
        'security/ir.model.access.csv',
        'data/res_lang_data.xml',
        'data/contractor_data.xml',
        'views/contractor_company_views.xml',
        'views/contractor_worker_views.xml',
        'views/contractor_document_views.xml',
        'views/contractor_config_views.xml',
        'views/res_config_settings_views.xml',
        'views/contractor_menus.xml',
        'views/portal_templates.xml',
    ],
    'installable': True,
    'application': True,
}
