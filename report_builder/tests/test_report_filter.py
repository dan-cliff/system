# -*- coding: utf-8 -*-
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestReportFilter(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.match, cls.other = cls.env['res.partner'].create([
            {'name': 'Report Filter Match', 'ref': 'RBF-1', 'is_company': True},
            {'name': 'Report Filter Other', 'ref': 'RBF-2', 'is_company': False},
        ])
        cls.report = cls.env['report.builder'].create({
            'name': 'Filter Test',
            'model_id': cls.env['ir.model']._get_id('res.partner'),
            'report_format': 'csv',
        })

    def _records(self, domain):
        self.report.domain = domain
        return self.report._get_records()

    def test_domain_widget_format(self):
        self.assertEqual(self._records('[("ref", "=", "RBF-1")]'), self.match)
        self.assertEqual(self._records(
            '["&", ("ref", "in", ["RBF-1", "RBF-2"]), ("is_company", "=", False)]'
        ), self.other)

    def test_json_format(self):
        self.assertEqual(self._records(
            '[["ref", "like", "RBF-"], ["is_company", "=", true]]'), self.match)

    def test_dynamic_values(self):
        records = self._records(
            '[("ref", "like", "RBF-"), ("create_uid", "=", uid), '
            '("create_date", ">=", (context_today() - relativedelta(days=2)).strftime("%Y-%m-%d"))]')
        self.assertEqual(records, self.match | self.other)

    def test_empty_filter_returns_all(self):
        for domain in ('[]', '', False):
            self.assertLessEqual(self.match | self.other, self._records(domain))

    def test_invalid_filter_raises(self):
        for domain in ('[("ref", "=", ', '[("ref", "=", unknown_name)]', '"text"'):
            with self.assertRaises(UserError):
                self._records(domain)
