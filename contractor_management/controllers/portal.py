import base64

from odoo import fields, http
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.http import request

from odoo.addons.portal.controllers.portal import CustomerPortal

PORTAL_MANAGER = 'contractor_management.group_contractor_portal_manager'

COMPANY_FIELDS = ['name', 'vat', 'street', 'street2', 'city', 'zip', 'email', 'phone', 'website']
WORKER_FIELDS = ['name', 'email', 'phone', 'function', 'emergency_contact_name', 'emergency_contact_phone']


class ContractorPortal(CustomerPortal):
    """The contractor portal: Contractor Managers manage their company's
    details, workers and documents; every Contractor Worker sees their own
    details. Everything runs as the portal user, so the portal record rules
    and field checks of Contractor Management apply."""

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _contractor_worker(self):
        if request.env.user._is_public():
            return request.env['contractor.worker']
        return request.env['contractor.worker'].search([('login_user_id', '=', request.env.uid)], limit=1)

    def _contractor_is_manager(self):
        return request.env.user.has_group(PORTAL_MANAGER)

    def _contractor_values(self, **values):
        worker = self._contractor_worker()
        values.update({
            'contractor_worker': worker,
            'contractor_company': worker.contractor_company_id,
            'contractor_is_manager': self._contractor_is_manager(),
            'page_name': values.get('page_name', 'contractor'),
        })
        return values

    def _contractor_manager_or_404(self):
        worker = self._contractor_worker()
        if not worker or not self._contractor_is_manager():
            raise request.not_found()
        return worker

    @staticmethod
    def _date(value):
        try:
            return fields.Date.to_date(value) if value else False
        except ValueError:
            return False

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        if 'contractor_document_count' in counters:
            count = 0
            if self._contractor_is_manager():
                count = request.env['contractor.document'].search_count(
                    [('state', 'in', ('required', 'rejected'))])
            values['contractor_document_count'] = count
        return values

    # ------------------------------------------------------------------
    # Dashboard
    # ------------------------------------------------------------------
    @http.route('/my/contractor', type='http', auth='user', website=True)
    def contractor_home(self, **kw):
        worker = self._contractor_worker()
        if not worker:
            return request.redirect('/my')
        values = self._contractor_values()
        if values['contractor_is_manager']:
            documents = request.env['contractor.document'].search([])
            values.update(
                documents_todo=documents.filtered(lambda d: d.state in ('required', 'rejected')),
                documents_review=documents.filtered(lambda d: d.state == 'submitted'),
                worker_count=request.env['contractor.worker'].search_count([]),
            )
        return request.render('contractor_management.portal_contractor_home', values)

    # ------------------------------------------------------------------
    # Business details (managers)
    # ------------------------------------------------------------------
    @http.route('/my/contractor/company', type='http', auth='user', website=True, methods=['GET', 'POST'])
    def contractor_company(self, **post):
        worker = self._contractor_manager_or_404()
        company = worker.contractor_company_id
        error = None
        if request.httprequest.method == 'POST':
            vals = {name: (post.get(name) or '').strip() or False for name in COMPANY_FIELDS}
            if not vals['name']:
                error = request.env._('The company name is required.')
            else:
                try:
                    company.write(vals)
                    return request.redirect('/my/contractor/company?saved=1')
                except (AccessError, UserError, ValidationError) as e:
                    error = str(e)
        return request.render('contractor_management.portal_contractor_company', self._contractor_values(
            company=company, error=error, saved=post.get('saved'), page_name='contractor_company'))

    # ------------------------------------------------------------------
    # Workers (managers)
    # ------------------------------------------------------------------
    @http.route('/my/contractor/workers', type='http', auth='user', website=True)
    def contractor_workers(self, **kw):
        self._contractor_manager_or_404()
        workers = request.env['contractor.worker'].with_context(active_test=False).search([])
        return request.render('contractor_management.portal_contractor_workers', self._contractor_values(
            workers=workers, page_name='contractor_workers'))

    @http.route(['/my/contractor/workers/new', '/my/contractor/workers/<int:worker_id>'], type='http',
                auth='user', website=True, methods=['GET', 'POST'])
    def contractor_worker(self, worker_id=None, **post):
        me = self._contractor_manager_or_404()
        Worker = request.env['contractor.worker'].with_context(active_test=False)
        worker = Worker.browse()
        if worker_id:
            worker = Worker.search([('id', '=', worker_id)])
            if not worker:
                raise request.not_found()
        error = None
        if request.httprequest.method == 'POST':
            vals = {name: (post.get(name) or '').strip() or False for name in WORKER_FIELDS}
            vals['role_id'] = int(post['role_id']) if post.get('role_id') else False
            vals['start_date'] = self._date(post.get('start_date'))
            if worker:
                vals['active'] = bool(post.get('active'))
            if not vals['name']:
                error = request.env._('The worker\'s name is required.')
            else:
                try:
                    if worker:
                        worker.write(vals)
                    else:
                        vals['contractor_company_id'] = me.contractor_company_id.id
                        worker = Worker.create(vals)
                    return request.redirect('/my/contractor/workers/%d?saved=1' % worker.id)
                except (AccessError, UserError, ValidationError) as e:
                    error = str(e)
        return request.render('contractor_management.portal_contractor_worker', self._contractor_values(
            worker=worker, roles=request.env['contractor.worker.role'].search([]), error=error,
            saved=post.get('saved'), page_name='contractor_workers'))

    # ------------------------------------------------------------------
    # Documents (managers)
    # ------------------------------------------------------------------
    @http.route('/my/contractor/documents', type='http', auth='user', website=True)
    def contractor_documents(self, **kw):
        self._contractor_manager_or_404()
        documents = request.env['contractor.document'].search([('state', 'not in', ('cancelled', 'replaced'))])
        return request.render('contractor_management.portal_contractor_documents', self._contractor_values(
            documents=documents, page_name='contractor_documents'))

    @http.route('/my/contractor/documents/new', type='http', auth='user', website=True, methods=['GET', 'POST'])
    def contractor_document_new(self, **post):
        me = self._contractor_manager_or_404()
        if request.httprequest.method == 'POST' and post.get('document_type_id'):
            document = request.env['contractor.document'].create({
                'contractor_company_id': me.contractor_company_id.id,
                'document_type_id': int(post['document_type_id']),
            })
            return request.redirect('/my/contractor/documents/%d' % document.id)
        return request.render('contractor_management.portal_contractor_document_new', self._contractor_values(
            document_types=request.env['contractor.document.type'].search([]), page_name='contractor_documents'))

    @http.route('/my/contractor/documents/<int:document_id>', type='http', auth='user', website=True,
                methods=['GET', 'POST'])
    def contractor_document(self, document_id, **post):
        self._contractor_manager_or_404()
        document = request.env['contractor.document'].search([('id', '=', document_id)])
        if not document:
            raise request.not_found()
        error = None
        editable = document.state in ('required', 'rejected', 'submitted')
        if request.httprequest.method == 'POST' and editable:
            try:
                vals = {
                    'reference': (post.get('reference') or '').strip() or False,
                    'issue_date': self._date(post.get('issue_date')),
                }
                if document.requires_expiry:
                    vals['expiry_date'] = self._date(post.get('expiry_date'))
                files = request.httprequest.files.getlist('files')
                attachments = request.env['ir.attachment'].sudo()
                for upload in files:
                    if upload and upload.filename:
                        attachments |= attachments.create({
                            'name': upload.filename,
                            'datas': base64.b64encode(upload.read()),
                            'mimetype': upload.content_type or 'application/octet-stream',
                            'res_model': 'contractor.document',
                            'res_id': document.id,
                        })
                if attachments:
                    vals['attachment_ids'] = [(4, att.id) for att in attachments]
                document.write(vals)
                if post.get('submit'):
                    document.action_submit()
                return request.redirect('/my/contractor/documents/%d?saved=1' % document.id)
            except (AccessError, UserError, ValidationError) as e:
                error = str(e)
        return request.render('contractor_management.portal_contractor_document', self._contractor_values(
            document=document, editable=editable, error=error, saved=post.get('saved'),
            page_name='contractor_documents'))
