from datetime import timedelta

from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestContractorDocuments(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.electrical = cls.env.ref('contractor_management.service_electrical')
        cls.consulting = cls.env.ref('contractor_management.service_consulting')
        cls.company = cls.env['contractor.company'].create({
            'name': 'Test Electrical', 'service_ids': [(4, cls.electrical.id)]})
        cls.attachment = cls.env['ir.attachment'].create({'name': 'cert.pdf', 'raw': b'pdf'})

    def _open_types(self):
        docs = self.company.document_ids.filtered(lambda d: d.state not in ('cancelled', 'expired', 'replaced'))
        return docs.document_type_id

    def _approve_all(self):
        today = fields.Date.today()
        for doc in self.company.document_ids.filtered(lambda d: d.state == 'required'):
            doc.write({'attachment_ids': [(4, self.attachment.id)], 'issue_date': today,
                       'expiry_date': today + timedelta(days=100)})
            doc.action_submit()
            doc.action_approve()

    def test_documents_follow_services(self):
        expected = self.env['contractor.document.type'].search([]).filtered(
            lambda t: t._applies_to(self.company))
        self.assertEqual(self._open_types(), expected)
        self.company.service_ids = [(4, self.consulting.id)]
        self.assertIn(self.env.ref('contractor_management.document_type_professional_indemnity'), self._open_types())
        self.company.service_ids = [(3, self.consulting.id)]
        self.assertNotIn(self.env.ref('contractor_management.document_type_professional_indemnity'), self._open_types())

    def test_compliance_and_expiry(self):
        self.assertFalse(self.company.is_compliant)
        self._approve_all()
        self.assertTrue(self.company.is_compliant)
        self.company.action_start_onboarding()
        self.company.action_approve()
        self.assertEqual(self.company.state, 'approved')
        doc = self.company.document_ids.filtered(lambda d: d.state == 'approved')[:1]
        doc.expiry_date = fields.Date.today() - timedelta(days=1)
        self.env['contractor.document']._cron_check_expiry()
        self.assertEqual(doc.state, 'expired')
        self.assertFalse(self.company.is_compliant)
        renewal = self.company.document_ids.filtered(lambda d: d.renewal_of_id == doc)
        self.assertEqual(renewal.state, 'required')

    def test_worker_sits_under_company(self):
        worker = self.env['contractor.worker'].create({'name': 'Sam', 'contractor_company_id': self.company.id})
        self.assertEqual(worker.parent_id, self.company.partner_id)
