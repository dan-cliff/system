import base64

from odoo import fields, http
from odoo.exceptions import AccessError, UserError
from odoo.http import request

from odoo.addons.contractor_management.controllers.portal import ContractorPortal

TODO_STATES = ('not_started', 'in_progress', 'pending_upload')


class ContractorPortalLearning(ContractorPortal):
    """Training on the contractor portal. Workers do their own training in
    Learning's portal (/my/training); Contractor Managers also upload their
    workers' licences and qualifications here."""

    def _contractor_values(self, **values):
        values = super()._contractor_values(**values)
        worker = values['contractor_worker']
        records = request.env['lms.employee.record']
        if worker.employee_id:
            records = records.search([('employee_id', '=', worker.employee_id.id)])
        values['my_training_todo'] = records.filtered(lambda r: r.state in TODO_STATES)
        values['my_training_waiting'] = records.filtered(lambda r: r.state == 'pending_verification')
        values['my_training_done'] = records.filtered(lambda r: r.state == 'completed')
        if values.get('worker') and values['contractor_is_manager'] and values['worker'].employee_id:
            values['worker_training'] = records.search([
                ('employee_id', '=', values['worker'].employee_id.id),
                ('state', 'not in', ('lapsed',)),
            ])
        return values

    @http.route('/my/contractor/workers/<int:worker_id>/training/<int:record_id>/upload', type='http',
                auth='user', website=True, methods=['POST'])
    def contractor_worker_training_upload(self, worker_id, record_id, **post):
        self._contractor_manager_or_404()
        worker = request.env['contractor.worker'].with_context(active_test=False).search([('id', '=', worker_id)])
        record = request.env['lms.employee.record'].search([
            ('id', '=', record_id), ('employee_id', '=', worker.employee_id.id)]) if worker.employee_id else None
        if not record:
            raise request.not_found()
        upload = request.httprequest.files.get('upload_file')
        if upload and upload.filename:
            try:
                attachment = request.env['ir.attachment'].sudo().create({
                    'name': upload.filename,
                    'datas': base64.b64encode(upload.read()),
                    'res_model': 'lms.employee.record',
                    'res_id': record.id,
                    'mimetype': upload.content_type or 'application/octet-stream',
                })
                vals = {'attachment_ids': [(4, attachment.id)]}
                if record.state in ('not_started', 'pending_upload', 'in_progress'):
                    vals['state'] = 'pending_verification'
                if not record.start_date:
                    vals['start_date'] = fields.Date.today()
                record.write(vals)
            except (AccessError, UserError):
                return request.redirect('/my/contractor/workers/%d?upload_error=1' % worker.id)
        return request.redirect('/my/contractor/workers/%d?saved=1' % worker.id)
