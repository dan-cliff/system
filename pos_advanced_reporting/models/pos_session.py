import re

from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError


class PosSession(models.Model):
    _inherit = 'pos.session'

    # ------------------------------------------------------------------
    # Access
    # ------------------------------------------------------------------

    def _get_pos_advanced_reporting_user(self, employee_id=False):
        """The user whose "POS Advanced Reporting" permission decides
        access: the logged-in user here; pos_advanced_reporting_hr swaps
        in the cashier employee's linked user when the POS uses employee
        login."""
        return self.env.user

    def _check_pos_advanced_reporting_access(self, employee_id=False):
        users = [session._get_pos_advanced_reporting_user(employee_id) for session in self] or [self.env.user]
        if not all(user and user.has_group('pos_advanced_reporting.group_pos_advanced_reporting')
                   for user in users):
            raise AccessError(_("You need the \"POS Advanced Reporting\" permission to run session reports."))

    # ------------------------------------------------------------------
    # Reports
    # ------------------------------------------------------------------

    def _get_pos_advanced_report(self, report_code, employee_id=False):
        """The report (ir.actions.report), its data and a title for one of
        the reports offered in the POS, limited to this session."""
        self.ensure_one()
        if report_code == 'orders':
            # The session goes in `data` (with the cashier) so the report
            # re-checks the permission whenever it is rendered.
            report = self.env.ref('pos_advanced_reporting.action_report_pos_advanced_orders')
            data = {'session_id': self.id, 'employee_id': employee_id}
        elif report_code == 'sales_details':
            # The backend Sales Details wizard, run for this POS from the
            # session's opening time until now.
            report = self.env.ref('point_of_sale.sale_details_report')
            data = {
                'date_start': fields.Datetime.to_string(self.start_at or fields.Datetime.now()),
                'date_stop': fields.Datetime.to_string(fields.Datetime.now()),
                'config_ids': self.config_id.ids,
                'session_ids': False,
            }
        elif report_code == 'session':
            # Same data as the backend Session Report wizard
            # (pos.daily.sales.reports.wizard) for this session.
            report = self.env.ref('point_of_sale.sale_details_report')
            data = {
                'date_start': False,
                'date_stop': False,
                'config_ids': self.config_id.ids,
                'session_ids': self.ids,
            }
        else:
            raise UserError(_("Unknown report: %s", report_code))
        names = {
            'orders': _("Orders"),
            'sales_details': _("Sales Details"),
            'session': _("Session Report"),
        }
        title = _("%(report)s - %(session)s", report=names[report_code], session=self.name)
        return report, data, title

    def get_pos_advanced_report(self, report_code, employee_id=False):
        """Render one of the session reports as HTML for the POS pop-up.

        Called from the POS front end; ``employee_id`` is the logged-in
        cashier when the POS uses employee login (pos_hr). Returns the
        title, the report's HTML (shown in a sandboxed frame, so it never
        navigates the POS away) and the report action for the PDF
        download."""
        self.ensure_one()
        self._check_pos_advanced_reporting_access(employee_id)
        if self.state == 'closed':
            raise UserError(_("Reports can only be run for the current, open session."))
        report, data, title = self._get_pos_advanced_report(report_code, employee_id)
        html = self.env['ir.actions.report']._render_qweb_html(
            report.report_name, [] if report_code != 'orders' else self.ids, data=dict(data))[0]
        if isinstance(html, bytes):
            html = html.decode()
        # The pop-up shows the report in a sandboxed frame where scripts
        # can't run; drop them so they don't fill the console with errors.
        html = re.sub(r'<script\b[^>]*>.*?</script>', '', html, flags=re.S | re.I)
        return {
            'title': title,
            'html': str(html),
            'pdf_action': report.report_action(
                self if report_code == 'orders' else [], data=data, config=False),
        }

    # ------------------------------------------------------------------
    # Orders report helpers
    # ------------------------------------------------------------------

    def _get_pos_advanced_orders(self):
        self.ensure_one()
        return self.order_ids.filtered(lambda o: o.state != 'cancel').sorted('date_order')

    def _get_pos_advanced_product_summary(self):
        """Quantity and sales per product for the session's orders."""
        self.ensure_one()
        groups = self.env['pos.order.line']._read_group(
            [('order_id', 'in', self._get_pos_advanced_orders().ids)],
            groupby=['product_id'],
            aggregates=['qty:sum', 'price_subtotal:sum', 'price_subtotal_incl:sum'],
        )
        summary = [{
            'product': product.display_name,
            'qty': qty,
            'subtotal': subtotal,
            'subtotal_incl': subtotal_incl,
        } for product, qty, subtotal, subtotal_incl in groups]
        return sorted(summary, key=lambda line: -line['subtotal_incl'])
