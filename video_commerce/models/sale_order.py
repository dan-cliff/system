from odoo import api, fields, models


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    video_commerce_id = fields.Many2one(
        'video.commerce', string='Video', index='btree_not_null', ondelete='set null', copy=False,
        check_company=True, help='The video this order came from.')
    # Technical: a discount code outranks a clicked link.
    video_commerce_source = fields.Selection(
        [('link', 'Link Clicked'), ('code', 'Discount Code Used'), ('manual', 'Chosen by Hand')],
        string='Known From', readonly=True, copy=False)

    @api.model
    def _set_video_source(self, vals):
        if 'video_commerce_id' in vals and 'video_commerce_source' not in vals:
            return dict(vals, video_commerce_source='manual' if vals['video_commerce_id'] else False)
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([self._set_video_source(vals) for vals in vals_list])

    def write(self, vals):
        return super().write(self._set_video_source(vals))

    def _try_apply_code(self, code):
        result = super()._try_apply_code(code)
        if 'error' not in result:
            programs = self.sudo().code_enabled_rule_ids.filtered(lambda rule: rule.code == code).program_id
            video = programs and self.env['video.commerce'].sudo().search([
                ('loyalty_program_id', 'in', programs.ids), ('company_id', '=', self.company_id.id)], limit=1)
            if video:
                self.sudo().write({'video_commerce_id': video.id, 'video_commerce_source': 'code'})
        return result
