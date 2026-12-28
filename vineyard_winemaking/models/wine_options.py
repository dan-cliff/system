"""Option lists and winery setup under Vineyard › Configuration (CLAUDE.md > Choice fields)."""
from odoo import fields, models


class VineyardWineStyle(models.Model):
    _name = 'vineyard.wine.style'
    _inherit = ['vineyard.option.mixin']
    _description = 'Wine Style'
    _order = 'sequence, name, id'


class VineyardWineStage(models.Model):
    _name = 'vineyard.wine.stage'
    _inherit = ['vineyard.option.mixin']
    _description = 'Winemaking Stage'
    _order = 'sequence, name, id'


class VineyardVesselType(models.Model):
    _name = 'vineyard.vessel.type'
    _inherit = ['vineyard.option.mixin']
    _description = 'Vessel Type'
    _order = 'sequence, name, id'


class VineyardSalesChannel(models.Model):
    _name = 'vineyard.sales.channel'
    _inherit = ['vineyard.option.mixin']
    _description = 'Wine Sales Channel'
    _order = 'sequence, name, id'

    code = fields.Char(
        string='Technical Code', readonly=True, copy=False,
        help='Set on the channels that sales are counted against automatically.')

    _code_uniq = models.Constraint('UNIQUE(code)', 'Another sales channel already has this code.')


class VineyardVessel(models.Model):
    """A tank, barrel or other vessel wine is made or matured in."""
    _name = 'vineyard.vessel'
    _inherit = ['vineyard.option.mixin']
    _description = 'Vessel'
    _order = 'sequence, name, id'

    name = fields.Char(translate=False)
    type_id = fields.Many2one('vineyard.vessel.type', string='Type', ondelete='restrict')
    capacity = fields.Float(string='Capacity (L)', digits=(12, 1))
    year = fields.Date(string='Year Made', help='Barrels: the year it was first used, to follow its age.')
    company_id = fields.Many2one(
        'res.company', string='Company', required=True, index=True, default=lambda self: self.env.company)
    batch_ids = fields.Many2many(
        'vineyard.wine.batch', 'vineyard_wine_batch_vessel_rel', 'vessel_id', 'batch_id', string='Wine Batches')
    in_use = fields.Boolean(string='In Use', compute='_compute_in_use', compute_sudo=True)
    contents = fields.Char(compute='_compute_in_use', compute_sudo=True)

    def _compute_in_use(self):
        for vessel in self:
            batches = vessel.batch_ids.filtered(lambda b: b.state in ('making', 'cellar'))
            vessel.in_use = bool(batches)
            vessel.contents = ', '.join(batches.mapped('display_name'))
