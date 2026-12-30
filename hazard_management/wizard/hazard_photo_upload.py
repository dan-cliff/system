# -*- coding: utf-8 -*-
from odoo import fields, models
from odoo.exceptions import UserError


class HazardPhotoUpload(models.TransientModel):
    """Upload several photos to a hazard at once (e.g. straight from a phone)."""
    _name = 'hazard.photo.upload'
    _description = 'Upload Hazard Photos'

    hazard_id = fields.Many2one('hazard.report', required=True, ondelete='cascade')
    attachment_ids = fields.Many2many(
        'ir.attachment', 'hazard_photo_upload_attachment_rel', 'wizard_id', 'attachment_id', string='Photos')

    def action_upload(self):
        self.ensure_one()
        images = self.attachment_ids.filtered(lambda a: (a.mimetype or '').startswith('image/'))
        if not images:
            raise UserError(self.env._('Choose one or more image files to upload.'))
        sequence = max(self.hazard_id.photo_ids.mapped('sequence') or [0])
        vals_list = []
        for attachment in images:
            sequence += 1
            vals_list.append({
                'hazard_id': self.hazard_id.id,
                'name': (attachment.name or '').rsplit('.', 1)[0],
                'image_1920': attachment.datas,
                'sequence': sequence,
            })
        self.env['hazard.photo'].create(vals_list)
        # The uploads were only a carrier for the images: drop them.
        self.attachment_ids.sudo().unlink()
        return {'type': 'ir.actions.act_window_close'}
