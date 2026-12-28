from odoo import api, fields, models


class VineyardPlanting(models.Model):
    _name = 'vineyard.planting'
    _inherit = ['vineyard.planting', 'advanced.accounts.remap.mixin']
    _adv_remap = {'adv_supplier_id': 'supplier_id'}

    supplier_id = fields.Many2one(string='Nursery (Partner)')
    adv_supplier_id = fields.Many2one(
        'advanced.account', string='Nursery', ondelete='set null', tracking=True,
        compute='_compute_adv_remap', store=True, readonly=False, precompute=True,
        help='Who supplied the vines.')

    @api.onchange('adv_supplier_id')
    def _onchange_adv_supplier_id(self):
        self._adv_remap_push('adv_supplier_id')
