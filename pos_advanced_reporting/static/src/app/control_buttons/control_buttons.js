import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { SelectionPopup } from "@point_of_sale/app/components/popups/selection_popup/selection_popup";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { ControlButtons } from "@point_of_sale/app/screens/product_screen/control_buttons/control_buttons";
import { PosAdvancedReportDialog } from "@pos_advanced_reporting/app/report_dialog/report_dialog";

patch(ControlButtons.prototype, {
    /**
     * The logged-in cashier: the Odoo user, or with employee login (pos_hr)
     * the employee, whose linked user's permission is checked by
     * pos_advanced_reporting_hr.
     */
    get posAdvancedReportingCashier() {
        return this.pos.getCashier();
    },

    get showPosAdvancedReporting() {
        return Boolean(this.posAdvancedReportingCashier?._pos_advanced_reporting);
    },

    async clickPosAdvancedReports() {
        // Close the Actions pop-up first so the report picker isn't stacked on it.
        this.props.close?.();
        const reports = [
            { id: 1, label: _t("Orders"), item: "orders" },
            { id: 2, label: _t("Sales Details"), item: "sales_details" },
            { id: 3, label: _t("Session Report"), item: "session" },
        ];
        const reportCode = await makeAwaitable(this.dialog, SelectionPopup, {
            title: _t("Reports - %s", this.pos.session.name),
            list: reports,
        });
        if (!reportCode) {
            return;
        }
        const cashier = this.posAdvancedReportingCashier;
        const employeeId = cashier?.model?.name === "hr.employee" ? cashier.id : false;
        const sessionId = this.pos.session.id;
        this.dialog.add(PosAdvancedReportDialog, {
            title: reports.find((report) => report.item === reportCode).label,
            load: () =>
                this.pos.data.call("pos.session", "get_pos_advanced_report", [
                    [sessionId],
                    reportCode,
                    employeeId,
                ]),
        });
    },
});
