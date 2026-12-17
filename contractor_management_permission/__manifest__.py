{
    'name': 'Contractor Management - Permission Management',
    'version': '19.0.1.0.0',
    'category': 'Services/Contractors',
    'summary': 'Standard Permission Management roles for Contractor Management',
    'description': """
        Installs automatically when both Contractor Management and Permission
        Management are installed. Adds the standard roles:

        - Contractor Management – Administrator: everything, including deleting,
          approving companies, reviewing documents and Configuration.
        - Contractor Management – Manager: create and edit their own and their
          team's companies, workers and documents. No deleting.
        - Contractor Management – Employee: create and edit their own companies,
          workers and documents. No deleting.
        - Contractor Management – Document Reviewer: view all companies and
          workers, and review every document.
        - Contractor Management – Approver: view all companies, workers and
          documents, and approve, suspend or reset companies.
        - Contractor Management – Contractor Manager and – Contractor Worker:
          portal roles for a contractor company's own people.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['contractor_management', 'permission_management'],
    'data': [
        'data/permission_role_data.xml',
    ],
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
