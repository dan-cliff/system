"""Option lists managed under Vineyard › Configuration (CLAUDE.md > Choice fields)."""
from odoo import fields, models


class VineyardOptionMixin(models.AbstractModel):
    _name = 'vineyard.option.mixin'
    _description = 'Vineyard Option'
    _order = 'sequence, name, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    description = fields.Text(translate=True)


class VineyardRegion(models.Model):
    _name = 'vineyard.region'
    _inherit = ['vineyard.option.mixin']
    _description = 'Wine Region'
    _order = 'sequence, name, id'


class VineyardGrapeColour(models.Model):
    _name = 'vineyard.grape.colour'
    _inherit = ['vineyard.option.mixin']
    _description = 'Grape Colour'
    _order = 'sequence, name, id'


class VineyardVariety(models.Model):
    _name = 'vineyard.variety'
    _inherit = ['vineyard.option.mixin']
    _description = 'Grape Variety'
    _order = 'sequence, name, id'

    colour_id = fields.Many2one('vineyard.grape.colour', string='Colour', ondelete='restrict')


class VineyardClone(models.Model):
    _name = 'vineyard.clone'
    _inherit = ['vineyard.option.mixin']
    _description = 'Clone'
    _order = 'sequence, name, id'

    variety_id = fields.Many2one(
        'vineyard.variety', string='Variety', ondelete='restrict',
        help='Only offered for this variety. Leave empty to offer it for every variety.')


class VineyardRootstock(models.Model):
    _name = 'vineyard.rootstock'
    _inherit = ['vineyard.option.mixin']
    _description = 'Rootstock'
    _order = 'sequence, name, id'


class VineyardSoilType(models.Model):
    _name = 'vineyard.soil.type'
    _inherit = ['vineyard.option.mixin']
    _description = 'Soil Type'
    _order = 'sequence, name, id'


class VineyardTrellis(models.Model):
    _name = 'vineyard.trellis'
    _inherit = ['vineyard.option.mixin']
    _description = 'Trellis System'
    _order = 'sequence, name, id'


class VineyardIrrigation(models.Model):
    _name = 'vineyard.irrigation'
    _inherit = ['vineyard.option.mixin']
    _description = 'Irrigation Method'
    _order = 'sequence, name, id'


class VineyardPlantingType(models.Model):
    _name = 'vineyard.planting.type'
    _inherit = ['vineyard.option.mixin']
    _description = 'Planting Type'
    _order = 'sequence, name, id'

    # Technical: the vine count is worked out from it.
    effect = fields.Selection(
        [('add', 'Adds vines'), ('remove', 'Removes vines')], string='Effect on Vine Count',
        required=True, default='add')


class VineyardGrowthStage(models.Model):
    """Growth stages, numbered as in the modified Eichhorn-Lorenz (E-L) system."""
    _name = 'vineyard.growth.stage'
    _inherit = ['vineyard.option.mixin']
    _description = 'Growth Stage'
    _order = 'sequence, name, id'

    code = fields.Char(string='E-L Stage', help='The stage\'s number in the modified Eichhorn-Lorenz (E-L) system.')


class VineyardVineCondition(models.Model):
    _name = 'vineyard.vine.condition'
    _inherit = ['vineyard.option.mixin']
    _description = 'Vine Condition'
    _order = 'sequence, name, id'


class VineyardIssueType(models.Model):
    _name = 'vineyard.issue.type'
    _inherit = ['vineyard.option.mixin']
    _description = 'Issue Type'
    _order = 'sequence, name, id'


class VineyardIssue(models.Model):
    _name = 'vineyard.issue'
    _inherit = ['vineyard.option.mixin']
    _description = 'Vineyard Issue'
    _order = 'sequence, name, id'

    type_id = fields.Many2one('vineyard.issue.type', string='Type', ondelete='restrict')


class VineyardSeverity(models.Model):
    _name = 'vineyard.severity'
    _inherit = ['vineyard.option.mixin']
    _description = 'Severity'
    _order = 'sequence, name, id'

    color = fields.Integer(string='Colour')


class VineyardObservationType(models.Model):
    _name = 'vineyard.observation.type'
    _inherit = ['vineyard.option.mixin']
    _description = 'Observation Type'
    _order = 'sequence, name, id'


class VineyardHarvestMethod(models.Model):
    _name = 'vineyard.harvest.method'
    _inherit = ['vineyard.option.mixin']
    _description = 'Harvest Method'
    _order = 'sequence, name, id'


class VineyardGrapeGrade(models.Model):
    _name = 'vineyard.grape.grade'
    _inherit = ['vineyard.option.mixin']
    _description = 'Grape Grade'
    _order = 'sequence, name, id'
