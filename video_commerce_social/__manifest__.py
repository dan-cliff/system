{
    'name': 'Shop the Video - Social Manager',
    'version': '19.0.1.0.0',
    'category': 'Marketing/Video Production',
    'summary': "Videos' ad revenue from YouTube, and their links updated on YouTube",
    'description': """
Installs automatically when Shop the Video and Social Manager are installed.

* The YouTube income Social Manager imports counts towards the video it was
  earned by, including videos that were not published from Social Manager.
* "Update on YouTube" puts the video's product links in its description on
  YouTube, replacing the links put there before and keeping everything else. It
  has its own permission.
""",
    'author': "Cliff's Country Crafts",
    'license': 'LGPL-3',
    'depends': ['video_commerce', 'social_manager'],
    'data': [
        'security/video_commerce_social_security.xml',
        'views/video_commerce_views.xml',
    ],
    'auto_install': True,
    'installable': True,
}
