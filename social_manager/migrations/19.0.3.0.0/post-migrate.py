"""19.0.3.0.0: posts can belong to several companies.

A post's companies become those of its Pages / Channels: AI proposals used to get the user's
current company whatever their channels. Posts without channels keep their company.
Publications, and so their comments, now belong to the company of their Page / Channel.
"""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    if not version:
        return
    cr.execute("""
        INSERT INTO social_post_company_rel (post_id, company_id)
        SELECT DISTINCT rel.post_id, channel.company_id
          FROM social_post_channel_rel rel
          JOIN social_channel channel ON channel.id = rel.channel_id
        ON CONFLICT DO NOTHING
    """)
    cr.execute("""
        INSERT INTO social_post_company_rel (post_id, company_id)
        SELECT post.id, post.company_id
          FROM social_post post
         WHERE post.company_id IS NOT NULL
           AND NOT EXISTS (SELECT 1 FROM social_post_company_rel rel WHERE rel.post_id = post.id)
        ON CONFLICT DO NOTHING
    """)
    cr.execute("""
        UPDATE social_post_publication publication
           SET company_id = channel.company_id
          FROM social_channel channel
         WHERE channel.id = publication.channel_id
           AND publication.company_id IS DISTINCT FROM channel.company_id
    """)
    cr.execute("""
        UPDATE social_comment comment
           SET company_id = publication.company_id
          FROM social_post_publication publication
         WHERE publication.id = comment.publication_id
           AND comment.company_id IS DISTINCT FROM publication.company_id
    """)
    cr.execute("""
        SELECT post.id
          FROM social_post post
         WHERE NOT EXISTS (SELECT 1 FROM social_post_company_rel rel
                            WHERE rel.post_id = post.id AND rel.company_id = post.company_id)
    """)
    env = api.Environment(cr, SUPERUSER_ID, {})
    posts = env['social.post'].browse([row[0] for row in cr.fetchall()])
    for name in ('company_id', 'income_total'):
        env.add_to_compute(posts._fields[name], posts)
    posts.flush_recordset()
