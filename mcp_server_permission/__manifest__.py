# -*- coding: utf-8 -*-
{
    'name': 'MCP Server - Permission Management',
    'version': '19.0.1.0.0',
    'category': 'Productivity',
    'summary': 'Standard Permission Management roles for the MCP Server',
    'description': """
        Installs automatically when both MCP Server and Permission Management
        are installed, and adds these roles:

        - MCP Server – Administrator: connect Claude, choose the exposed models,
          the MCP Server settings and every connection
        - MCP Server – Manager: connect Claude (as themselves)
        - MCP Server – Employee: connect Claude (as themselves)

        A connected client can only reach what the user can reach in Odoo.
    """,
    'author': "Cliff's Country Crafts",
    'depends': ['mcp_server', 'permission_management'],
    'data': [
        'data/permission_role_data.xml',
    ],
    'auto_install': True,
    'installable': True,
    'license': 'LGPL-3',
}
