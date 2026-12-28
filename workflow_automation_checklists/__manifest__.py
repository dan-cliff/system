# Part of Cliff's Country Crafts. See LICENSE file for full copyright and licensing details.

{
    'name': 'Workflow Automation - Checklists',
    'version': '19.0.1.0.0',
    'summary': 'Create Checklist step for workflows',
    'description': """
Workflow Automation - Checklists
================================

Installs automatically when both Workflow Automation and Checklists are
installed.

Adds a **Create Checklist** step type to workflows, also in the visual editor.
Any field of the new checklist can be set, including the ones other apps add
(Asset, Organisation, Account, ...), each with either:

* an absolute value: a chosen record, date, text, number, ...
* a relative value: the current user or company, a field on the trigger record
  (or on a record it links to), the trigger record itself, a date before or
  after the run or a date on the record, text with placeholders, or the result
  of an earlier step.
    """,
    'author': "Cliff's Country Crafts",
    'category': 'Technical',
    'license': 'OPL-1',
    'depends': ['workflow_automation', 'checklists'],
    'data': [
        'security/ir.model.access.csv',
        'views/workflow_step_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'workflow_automation_checklists/static/src/*',
        ],
    },
    'installable': True,
    'auto_install': True,
}
