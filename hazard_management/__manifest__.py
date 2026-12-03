# -*- coding: utf-8 -*-
{
    'name': 'Hazards',
    'version': '19.0.1.0.0',
    'category': 'Human Resources/Health & Safety',
    'summary': 'Report workplace hazards, assess their risk and track the actions that control them',
    'description': """
        Hazards

        Anyone can report a hazard they spot at work, with photos, where it is
        and what they did straight away. The hazard is then:

        - Assessed: likelihood × consequence gives a risk score and a risk level
          (Low, Medium, High, Extreme, … from Configuration), before and after
          controls (residual risk)
        - Controlled: corrective actions, classified by the Hierarchy of
          Controls (Eliminate, Substitute, Engineering, Administrative, PPE),
          each assigned to a user with a due date
        - Closed once every action is done (the Hazards: Close permission)

        Actions: when the Actions app (advanced_actions) is installed, the
        "Hazards - Actions" bridge installs automatically and every hazard
        action is kept in Actions, linked back to its hazard (existing actions
        are moved there, and moved back if the bridge is uninstalled). Without
        Actions, Hazards keeps its own simple actions with a form of their own.

        Photos: upload several at once from a phone or computer.
        Categories, likelihoods, consequences, risk levels and control types
        are option lists under Configuration.

        Access: per-record-type permissions for Permission Management (see
        CLAUDE.md > Permissions), plus a Close workflow permission. With
        Organisation Structure installed, hazards get the Division / Business
        Unit / Location / Department fields automatically.
        AI Hazard Analysis (hazard_ai_analysis) adds raising hazards from photos.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['base_setup', 'mail', 'hr'],
    'data': [
        'security/hazard_security.xml',
        'security/ir.model.access.csv',
        'data/res_lang_data.xml',
        'data/hazard_sequence_data.xml',
        'data/hazard_option_data.xml',
        'views/hazard_photo_views.xml',
        'views/hazard_action_views.xml',
        'views/hazard_report_views.xml',
        'views/hazard_option_views.xml',
        'views/res_config_settings_views.xml',
        'views/hazard_menus.xml',
    ],
    'application': True,
    'installable': True,
    'license': 'LGPL-3',
}
