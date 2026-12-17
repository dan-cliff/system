from odoo import fields, models


class ContractorWorkerRole(models.Model):
    """A worker's role or trade (e.g. Electrician, Labourer, Supervisor)."""
    _name = 'contractor.worker.role'
    _description = 'Contractor Worker Role'
    _order = 'sequence, name, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    description = fields.Text()

    _name_uniq = models.Constraint('UNIQUE (name)', 'A role with this name already exists.')
