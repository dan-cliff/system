{
    'name': 'Contractor Management - Learning',
    'version': '19.0.1.2.0',
    'category': 'Services/Contractors',
    'summary': 'Train contractor workers through Learning: Training Packages and courses',
    'description': """
        Switched on in Settings > Contractor Management > Integrations.

        Contractor training is done in Learning:

        - Each worker gets a linked employee record of type Contractor (made
          when they are first enrolled), which Learning tracks training on.
        - Automatic enrolment: a Training Package can be given to every
          contractor worker, or to the workers of companies providing chosen
          Services, or to workers with chosen Roles / Trades (Contractor
          Workers tab of the package). Workers are enrolled, and withdrawn
          from packages that no longer apply (unless already completed), as
          packages, companies and workers change. The packages of a Role /
          Trade can also be picked on the Role / Trade or
          Service itself.
        - Manual enrolment: "Enrol in Training Package" on the worker, and
          "Assign Training" for a single course (licence, qualification,
          induction, ...).
        - Workers and Contractor Companies get Training Packages and Training
          Records buttons; Learning's training records and package
          assignments get a Contractor Company field in their Organisation
          section.
        - Contractor portal: a worker with portal access does their own
          inductions and uploads their own licences and qualifications in
          Learning's portal (My Training); Contractor Managers also upload
          their workers' licences and qualifications from the worker's page.
          Licences and qualifications are completed once verified.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['contractor_management', 'learning_management'],
    'data': [
        'security/contractor_portal_security.xml',
        'security/ir.model.access.csv',
        'views/contractor_worker_views.xml',
        'views/lms_course_group_views.xml',
        'views/contractor_worker_role_views.xml',
        'views/portal_templates.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
