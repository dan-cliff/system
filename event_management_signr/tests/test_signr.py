import base64
import io
import zipfile
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import Form, tagged

from odoo.addons.event_management.tests.common import EventCase


def minimal_docx(text):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr('[Content_Types].xml', (
            '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
            'wordprocessingml.document.main+xml"/></Types>'))
        archive.writestr('_rels/.rels', (
            '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
            'relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/officeDocument" Target="word/document.xml"/></Relationships>'))
        archive.writestr('word/document.xml', (
            '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/'
            f'2006/main"><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>'))
    return base64.b64encode(buffer.getvalue())


@tagged('post_install', '-at_install')
class TestSignr(EventCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.template = cls.env['signr.template'].create({
            'name': 'Vendor Agreement',
            'app_id': cls.env['ir.module.module'].search([('name', '=', 'event_management')]).id,
            'model_id': cls.env['ir.model']._get('em.registration').id,
            'document': minimal_docx('Agreement'), 'document_filename': 'agreement.docx',
            'role_ids': [(0, 0, {
                'name': 'Vendor', 'signer_source': 'field',
                'partner_field_id': cls.env['ir.model.fields']._get('em.registration', 'partner_id').id})],
        })
        cls.startClassPatcher(patch.object(
            type(cls.env['signr.template']), '_signr_docx_to_pdf', lambda self, docx: b'%PDF-1.4 test'))

    def _wizard(self, **values):
        context = self.event.action_em_request_signatures()['context']
        return self.env['em.signature.wizard'].with_context(context).create({'template_id': self.template.id, **values})

    def test_registration_is_available_for_templates(self):
        self.assertIn(self.env['ir.model']._get('em.registration'), self.template.available_model_ids)

    def test_send_to_all_vendors(self):
        first = self._register('vendor', {self.stall: 1}, business_name='A', email='a@example.com')
        second = self._register('vendor', {self.stall: 1}, business_name='B', email='b@example.com')
        self._register()
        wizard = self._wizard()
        self.assertEqual(wizard.registration_ids, first | second)
        wizard.action_send()
        requests = self.env['signr.request'].search(
            [('res_model', '=', 'em.registration'), ('res_id', 'in', (first | second).ids)])
        self.assertEqual(set(requests.mapped('state')), {'sent'})
        self.assertEqual(requests.signer_ids.partner_id, (first | second).partner_id)
        self.event.invalidate_recordset()
        self.assertEqual((self.event.em_signed_count, self.event.em_sign_request_count), (0, 2))
        with self.assertRaises(UserError):
            self._wizard().action_send()

    def test_one_registration(self):
        registration = self._register('vendor', {self.stall: 1}, business_name='A')
        action = registration.action_signr_request_signature()
        self.assertTrue(registration.partner_id)
        with Form(self.env['signr.request'].with_context(action['context']), view=action['views'][0][0]) as form:
            form.template_id = self.template
        request = form.save()
        self.assertEqual(request.signer_ids.partner_id, registration.partner_id)
        request.action_send()
        self.assertEqual(request.state, 'sent')
