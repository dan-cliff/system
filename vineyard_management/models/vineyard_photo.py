from odoo import fields, models


class VineyardPhoto(models.Model):
    """A photo of an inspection or an observation."""
    _name = 'vineyard.photo'
    _description = 'Vineyard Photo'
    _inherit = ['image.mixin']
    _order = 'sequence, id'

    inspection_id = fields.Many2one('vineyard.inspection', string='Inspection', ondelete='cascade', index=True)
    observation_id = fields.Many2one('vineyard.observation', string='Observation', ondelete='cascade', index=True)
    name = fields.Char(string='Caption')
    sequence = fields.Integer(default=10)
    image_1920 = fields.Image(required=True)
    date_taken = fields.Datetime(string='Taken At', default=fields.Datetime.now)

    _one_parent = models.Constraint(
        'CHECK((inspection_id IS NULL) != (observation_id IS NULL))',
        'A photo belongs to either an inspection or an observation.')
