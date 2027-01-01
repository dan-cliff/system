from odoo import fields, models


class AdvancedTimesheetWorkType(models.Model):
    _inherit = 'advanced.timesheet.work.type'

    em_event_ids = fields.Many2many(
        'em.event', 'em_event_work_type_rel', 'work_type_id', 'event_id', string='Events', readonly=True, copy=False,
        groups='event_management.group_em_user')
