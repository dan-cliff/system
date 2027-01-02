{
    'name': 'Social Manager - Video Production',
    'version': '19.0.1.0.0',
    'category': 'Marketing/Social Manager',
    'summary': 'Share YouTube channels, and keep Video Ideas and Proposed Posts in sync',
    'description': """
Installs automatically when both Social Manager and Video Production are
installed. Turn it on in Settings > Social Manager > Integrations > Video
Production.

* Social Manager's YouTube Platform and its Pages / Channels are kept in Video
  Production's Platforms and Channels. Those can't be deleted there; others can
  still be added by hand.
* A Video Idea for one of those channels gets a Proposed Post and the other way
  round. Title, content, channels, dismissing (Not Pursuing), archiving and
  deleting follow in both directions, until the post is progressed.
* Both records show that they are synced, with a link to the other one.
""",
    'author': "Cliff's Country Crafts",
    'license': 'LGPL-3',
    'depends': ['social_manager', 'video_production'],
    'data': [
        'views/res_config_settings_views.xml',
        'views/video_platform_views.xml',
        'views/video_idea_views.xml',
        'views/social_post_views.xml',
    ],
    'auto_install': True,
    'installable': True,
}
