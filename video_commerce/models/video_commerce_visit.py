from odoo import api, fields, models


class VideoCommerceVisit(models.Model):
    """Clicks on a video's links, added up per day. Nothing about the visitor is kept."""
    _name = 'video.commerce.visit'
    _description = 'Video Link Clicks'
    _order = 'date desc, id desc'
    _rec_name = 'video_id'

    video_id = fields.Many2one(
        'video.commerce', string='Video', required=True, readonly=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='video_id.company_id', store=True)
    product_tmpl_id = fields.Many2one(
        'product.template', string='Product', readonly=True, ondelete='cascade',
        help="Empty for clicks on the video's own link.")
    date = fields.Date(required=True, readonly=True)
    count = fields.Integer(string='Clicks', readonly=True)

    _one_per_day = models.UniqueIndex('(video_id, COALESCE(product_tmpl_id, 0), date)')

    @api.model
    def _count_click(self, video, product=None):
        """Add a click in one statement, so that simultaneous clicks all count."""
        tz = video.company_id.partner_id.tz or self.env.context.get('tz')
        self.env.cr.execute("""
            INSERT INTO video_commerce_visit
                        (video_id, company_id, product_tmpl_id, date, count,
                         create_uid, create_date, write_uid, write_date)
                 VALUES (%(video)s, %(company)s, %(product)s, %(date)s, 1,
                         %(uid)s, now() AT TIME ZONE 'UTC', %(uid)s, now() AT TIME ZONE 'UTC')
            ON CONFLICT (video_id, COALESCE(product_tmpl_id, 0), date)
              DO UPDATE SET count = video_commerce_visit.count + 1, write_date = now() AT TIME ZONE 'UTC'
        """, {
            'video': video.id,
            'company': video.company_id.id,
            'product': product.id if product else None,
            'date': fields.Date.context_today(self.with_context(tz=tz)),
            'uid': self.env.uid,
        })
        self.invalidate_model()
        video.invalidate_recordset(['click_count', 'visit_ids'])
