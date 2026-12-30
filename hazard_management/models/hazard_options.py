# -*- coding: utf-8 -*-
"""Option lists managed under Hazards › Configuration (CLAUDE.md > Choice fields)."""
from odoo import api, fields, models


class HazardCategory(models.Model):
    _name = 'hazard.category'
    _description = 'Hazard Category'
    _order = 'sequence, name, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    description = fields.Text(
        translate=True, help='What belongs in this category. The AI Hazard Analysis reads it too.')


class HazardLikelihood(models.Model):
    _name = 'hazard.likelihood'
    _description = 'Hazard Likelihood'
    _order = 'score, id'

    name = fields.Char(required=True, translate=True)
    score = fields.Integer(required=True, help='Multiplied by the consequence score to give the risk score.')
    active = fields.Boolean(default=True)
    description = fields.Text(translate=True)


class HazardConsequence(models.Model):
    _name = 'hazard.consequence'
    _description = 'Hazard Consequence'
    _order = 'score, id'

    name = fields.Char(required=True, translate=True)
    score = fields.Integer(required=True, help='Multiplied by the likelihood score to give the risk score.')
    active = fields.Boolean(default=True)
    description = fields.Text(translate=True)


class HazardRiskLevel(models.Model):
    _name = 'hazard.risk.level'
    _description = 'Hazard Risk Level'
    _order = 'min_score, id'

    name = fields.Char(required=True, translate=True)
    min_score = fields.Integer(
        string='From Score', required=True,
        help='The lowest risk score (likelihood × consequence) at this level. A level runs up to the '
             'next level\'s From Score.')
    color = fields.Integer(string='Colour')
    action_days = fields.Integer(
        string='Act Within (Days)', default=30,
        help='Default due date for the actions raised for a hazard at this level.')
    active = fields.Boolean(default=True)
    description = fields.Text(translate=True)

    @api.model
    def _for_score(self, score):
        """The risk level a score falls in (the highest From Score at or below it)."""
        if not score:
            return self.browse()
        return self.search([('min_score', '<=', score)], order='min_score desc', limit=1)


class HazardControlType(models.Model):
    """Hierarchy of Controls: how an action controls a hazard."""
    _name = 'hazard.control.type'
    _description = 'Hazard Control Type'
    _order = 'sequence, name, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10, help='Most effective controls first.')
    active = fields.Boolean(default=True)
    description = fields.Text(translate=True)
