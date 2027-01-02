"""19.0.1.2.0: productions, and their shoots, edit jobs, reviews and metadata, can belong to
several companies. Productions keep their company; the records of a production get the same."""
from odoo import SUPERUSER_ID, api
from odoo.tools import SQL


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    for name in ('video.production', 'video.shoot', 'video.edit.job', 'video.review', 'video.metadata'):
        model = env[name]
        field = model._fields['company_ids']
        table = SQL.identifier(model._table)
        source = SQL('record.company_id') if name == 'video.production' else SQL('production.company_id')
        join = SQL() if name == 'video.production' else SQL(
            'JOIN video_production production ON production.id = record.production_id')
        cr.execute(SQL(
            'INSERT INTO %s (%s, %s) SELECT record.id, %s FROM %s record %s WHERE %s IS NOT NULL ON CONFLICT DO NOTHING',
            SQL.identifier(field.relation), SQL.identifier(field.column1), SQL.identifier(field.column2),
            source, table, join, source))
        if name != 'video.production':
            cr.execute(SQL(
                'UPDATE %s record SET company_id = production.company_id FROM video_production production'
                ' WHERE production.id = record.production_id', table))
    env.invalidate_all()
