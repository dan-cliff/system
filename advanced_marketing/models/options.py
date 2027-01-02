from odoo import api, fields, models


class AdvancedMarketingCampaignStage(models.Model):
    _name = 'advanced.marketing.campaign.stage'
    _description = 'Campaign Stage'
    _order = 'sequence, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    fold = fields.Boolean("Folded in Kanban")
    active = fields.Boolean(default=True)


class AdvancedMarketingTag(models.Model):
    _name = 'advanced.marketing.tag'
    _description = 'Marketing Tag'
    _order = 'sequence, name'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    color = fields.Integer()
    active = fields.Boolean(default=True)

    _name_uniq = models.Constraint('unique (name)', "This tag already exists.")


class AdvancedMarketingOptoutReason(models.Model):
    _name = 'advanced.marketing.optout.reason'
    _description = 'Unsubscribe Reason'
    _order = 'sequence, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)


class AdvancedMarketingTemplateCategory(models.Model):
    _name = 'advanced.marketing.template.category'
    _description = 'Email Template Category'
    _order = 'sequence, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)


class AdvancedMarketingTemplate(models.Model):
    _name = 'advanced.marketing.template'
    _description = 'Email Template'
    _order = 'sequence, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    category_id = fields.Many2one('advanced.marketing.template.category', string="Category")
    subject = fields.Char(translate=True)
    preview_text = fields.Char(translate=True)
    design = fields.Json("Design", default=lambda self: self.env['advanced.marketing.design']._default_design())

    @api.model_create_multi
    def create(self, vals_list):
        Design = self.env['advanced.marketing.design']
        return super().create([dict(vals, design=Design._clean(vals['design'])) if 'design' in vals else vals
                               for vals in vals_list])

    def write(self, vals):
        if 'design' in vals:
            vals = dict(vals, design=self.env['advanced.marketing.design']._clean(vals['design']))
        return super().write(vals)


class AdvancedMarketingFilter(models.Model):
    _name = 'advanced.marketing.filter'
    _description = 'Saved Audience Filter'
    _order = 'sequence, name'

    name = fields.Char(required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    model_id = fields.Many2one(
        'ir.model', string="Recipients", required=True, ondelete='cascade',
        domain=lambda self: self.env['advanced.marketing.audience.mixin']._audience_model_domain())
    model_name = fields.Char(related='model_id.model', string="Model Name")
    domain = fields.Char("Filter", default='[]', required=True)
