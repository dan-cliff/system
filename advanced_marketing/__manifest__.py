{
    'name': 'Marketing Manager',
    'version': '19.0.1.1.0',
    'category': 'Marketing/Marketing Manager',
    'summary': 'Email and SMS marketing, automations, marketing cards and tracked links in one app',
    'description': """
Marketing Manager
=================
One app in place of Odoo's Email Marketing, SMS Marketing, Link Tracker,
Marketing Card and Marketing Automation. It does not use any of them.

* Campaigns bring emails, texts, automations, cards and links together.
* Emails are made in a drag-and-drop designer, and can be scheduled, A/B
  tested and followed: delivered, opened, clicked, replied, bounced.
* Text messages with merge tags, short links and an unsubscribe link.
* Automations are drawn in the visual editor of Workflow Automation: messages,
  waits, conditions, lists, tags, activities, server actions and workflows,
  reacting to opens, clicks, replies and bounces.
* Marketing cards: a picture with each recipient's own name and photo, to share
  on social media.
* Tracked short links with clicks per day, campaign and country.
* Mailing lists and contacts, with a page where people manage their own
  subscriptions. Mailings can also go to records of other apps.
* Emails are sent with the provider chosen in Settings (Postmark, Twilio,
  MailChimp or an outgoing mail server) and texts with each company's SMS
  provider (Odoo or Twilio).
* Installing it copies the data of Odoo's marketing apps and then UNINSTALLS them,
  with their bridges to other apps. One that another app needs stays installed, and
  all of them stay when the data could not be copied completely. Flows of Odoo's
  Marketing Automation are not copied. Links in messages sent before keep working.
""",
    'author': "Cliff's Country Crafts",
    'license': 'LGPL-3',
    'depends': ['base_setup', 'mail', 'sms', 'phone_validation', 'utm', 'http_routing', 'hr', 'workflow_automation'],
    'data': [
        'security/advanced_marketing_security.xml',
        'security/ir.model.access.csv',
        'data/res_lang_data.xml',
        'data/marketing_option_data.xml',
        'data/ir_cron_data.xml',
        'views/public_templates.xml',
        'views/campaign_views.xml',
        'views/mailing_views.xml',
        'views/trace_views.xml',
        'views/wizard_views.xml',
        'views/audience_views.xml',
        'views/link_views.xml',
        'views/card_views.xml',
        'views/automation_views.xml',
        'views/option_views.xml',
        'views/res_config_settings_views.xml',
        'views/menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'advanced_marketing/static/src/marketing.scss',
            'advanced_marketing/static/src/dashboard/*',
            'advanced_marketing/static/src/designer/*',
            # after the canvas they extend
            'advanced_marketing/static/src/canvas/*',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': True,
}
