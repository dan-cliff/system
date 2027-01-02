from datetime import date

from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    # Technical: vintages are worked out from it (CLAUDE.md > Choice fields).
    vineyard_season_month = fields.Selection([
        ('1', 'January'), ('2', 'February'), ('3', 'March'), ('4', 'April'), ('5', 'May'), ('6', 'June'),
        ('7', 'July'), ('8', 'August'), ('9', 'September'), ('10', 'October'), ('11', 'November'),
        ('12', 'December'),
    ], string='Growing Season Starts In', default='7', required=True)

    def _vineyard_vintage(self, day):
        """The vintage a day belongs to, as 1 January of its year. A season that
        starts mid-year is named after the year its grapes are picked in: with a
        July start, December 2026 belongs to vintage 2027."""
        if not day:
            return False
        month = int(self.vineyard_season_month or 7)
        return date(day.year + (1 if month > 1 and day.month >= month else 0), 1, 1)
