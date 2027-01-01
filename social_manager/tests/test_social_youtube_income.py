from datetime import date, timedelta
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from ..providers.youtube import YouTubeProvider

HEADERS = [{'name': 'day'}, {'name': 'video'}, {'name': 'estimatedRevenue'}]


@tagged('post_install', '-at_install')
class TestYoutubeIncome(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.currency = cls.env.ref('base.AUD')
        cls.currency.active = True
        cls.company, other_company = cls.env['res.company'].create([
            {'name': 'Aussie Zoo', 'currency_id': cls.currency.id},
            {'name': 'US Zoo', 'currency_id': cls.env.ref('base.USD').id}])
        cls.platform = cls.env.ref('social_manager.platform_youtube')
        cls.platform.company_id = cls.company
        account = cls.env['social.account'].create({
            'name': 'Zoo', 'platform_id': cls.platform.id, 'external_id': 'yt1', 'access_token': 'token',
            'company_id': cls.company.id})
        cls.channel = cls.env['social.channel'].create({
            'name': 'Zoo', 'platform_id': cls.platform.id, 'account_id': account.id, 'external_id': 'UC1',
            'company_id': cls.company.id, 'is_monetised': True})
        # The current company's currency must not be used.
        cls.channel = cls.channel.with_company(other_company)

    def _report(self, count):
        """`count` report rows, 10 videos a day."""
        return [[(date(2026, 9, 1) + timedelta(days=i // 10)).isoformat(), 'v%s' % (i % 10), 1.5]
                for i in range(count)]

    def _fetch(self, report, fail_from=None):
        """Import `report` through a mocked Analytics API; returns the parameters of each request."""
        calls = []

        def fake_request(provider, method, path, token=None, params=None, **kwargs):
            self.assertEqual((method, path), ('GET', 'https://youtubeanalytics.googleapis.com/v2/reports'))
            calls.append(params)
            start = params['startIndex']
            if fail_from and start >= fail_from:
                raise UserError('YouTube error (500): Backend Error')
            answer = {'columnHeaders': HEADERS}
            page = report[start - 1:start - 1 + params['maxResults']]
            if page:
                answer['rows'] = page
            return answer

        with patch.object(YouTubeProvider, '_request', fake_request):
            self.channel._fetch_income(date(2026, 9, 1), date(2026, 10, 1))
        return calls

    def test_asks_for_the_company_currency(self):
        calls = self._fetch([['2026-09-01', 'v1', 12.34], ['2026-09-01', 'v2', 0]])
        self.assertEqual([call['currency'] for call in calls], ['AUD'])
        income = self.channel.income_ids
        self.assertEqual(income.mapped('amount'), [12.34])  # videos that earned nothing are left out
        self.assertEqual(income.currency_id, self.currency)
        self.assertEqual((income.date, income.external_ref), (date(2026, 9, 1), 'yt-v1-2026-09-01'))

    def test_reads_every_page(self):
        calls = self._fetch(self._report(450))
        self.assertEqual([call['startIndex'] for call in calls], [1, 201, 401])
        self.assertEqual({call['currency'] for call in calls}, {'AUD'})
        self.assertEqual(len(self.channel.income_ids), 450)
        self.assertEqual(len(set(self.channel.income_ids.mapped('external_ref'))), 450)

    def test_last_page_exactly_full(self):
        calls = self._fetch(self._report(200))
        self.assertEqual([call['startIndex'] for call in calls], [1, 201])
        self.assertEqual(len(self.channel.income_ids), 200)

    def test_nothing_earned(self):
        self.assertEqual(len(self._fetch([])), 1)
        self.assertFalse(self.channel.income_ids)

    def test_failing_page_imports_nothing(self):
        """A partial report isn't imported; the next synchronisation reads it again."""
        self._fetch(self._report(450), fail_from=201)
        self.assertFalse(self.channel.income_ids)

    def test_imported_income_is_not_rewritten(self):
        self._fetch([['2026-09-01', 'v1', 10.0]])
        income = self.channel.income_ids
        self._fetch([['2026-09-01', 'v1', 15.0], ['2026-09-02', 'v1', 3.0]])
        self.assertEqual(income.amount, 10.0)
        self.assertEqual(sorted(self.channel.income_ids.mapped('amount')), [3.0, 10.0])
