# -*- coding: utf-8 -*-
{
    'name': 'MCP Server',
    'version': '19.0.1.1.0',
    'category': 'Productivity',
    'summary': "Let Claude (and other MCP clients) query and update this Odoo's records",
    'description': """
        A service-only support app: it adds no app of its own. It runs a Model
        Context Protocol (MCP) server at /mcp so that Claude can search, read,
        count, group, create and update Odoo records on behalf of a signed-in
        user.

        - Sign-in is OAuth 2.1 (authorization code + PKCE, dynamic client
          registration), so it works as a custom connector in claude.ai, the
          Claude apps and Claude Code. Each person signs in with their own
          Odoo login and approves the connection.
        - Every request runs as that user, so their access rights, record
          rules, permission roles and Organisation scoping all apply.
        - Administrators choose which models Claude may use (Settings > MCP
          Server > Exposed Models), whether it may create, edit or delete
          them, which fields stay hidden and which actions it may run.
        - Each user sees and revokes their own connections on the Security tab
          of My Preferences; administrators see everyone's under Settings > MCP
          Server > Connections and on each user's Security tab.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['base', 'base_setup', 'web'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/ir_cron_data.xml',
        'views/mcp_model_views.xml',
        'views/mcp_oauth_views.xml',
        'views/res_config_settings_views.xml',
        'views/res_users_views.xml',
        'views/oauth_templates.xml',
        'views/menus.xml',
    ],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
