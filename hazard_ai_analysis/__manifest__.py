# -*- coding: utf-8 -*-
{
    'name': 'AI Hazard Analysis',
    'version': '19.0.1.0.1',
    'category': 'Human Resources/Health & Safety',
    'summary': 'Upload photos of a workplace and let AI find the safety hazards, raise hazard reports and '
               'recommend corrective actions',
    'description': """
        AI Hazard Analysis

        A supporting app for Hazards. Upload photos of an area (a walk-through
        on a phone works well), add where they were taken, and Analyse with AI:

        - The AI (Claude, or Google Gemini) looks over every photo and lists the
          safety hazards it can see: what and where each one is, which photos
          show it, its category, likelihood and consequence (so its risk level),
          and what to do straight away
        - For each hazard it recommends one to three corrective actions,
          following the Hierarchy of Controls, with a priority and due date
        - Review the findings, untick any you don't agree with, and Create
          Hazard Reports: each becomes a hazard in Hazards with its photos, its
          risk assessed and its actions raised. With the Actions app installed
          the actions are Actions linked to their hazard; without it, they are
          Hazards' own actions
        - A progress overlay shows what the AI is doing while it works

        The AI is optional: it uses the Claude or Gemini key in Settings ›
        General Settings › Integrations, or the Odoo AI app's key. Without a
        key, the AI button is hidden and Settings › Hazards says where to add
        one. Settings › Hazards also holds the Workplace Context told to the AI.

        Access: per-record-type permissions for Permission Management (see
        CLAUDE.md > Permissions). Raising hazard reports also needs a Hazards
        permission.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['hazard_management'],
    'data': [
        'security/hazard_ai_security.xml',
        'security/ir.model.access.csv',
        'data/hazard_ai_sequence_data.xml',
        'views/hazard_photo_analysis_views.xml',
        'views/hazard_report_views.xml',
        'views/res_config_settings_views.xml',
        'views/hazard_ai_menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'hazard_ai_analysis/static/src/ai_progress/*',
        ],
    },
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
