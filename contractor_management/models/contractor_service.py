from odoo import fields, models


class ContractorService(models.Model):
    """A service a contractor company provides (e.g. Electrical, Asbestos
    Removal). The documents a company must submit follow its services."""
    _name = 'contractor.service'
    _description = 'Contractor Service'
    _order = 'sequence, name, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    description = fields.Text()
    document_type_ids = fields.Many2many(
        'contractor.document.type', 'contractor_document_type_service_rel', 'service_id', 'document_type_id',
        string='Required Documents',
        help='Documents every company providing this service must submit.')

    _name_uniq = models.Constraint('UNIQUE (name)', 'A service with this name already exists.')
