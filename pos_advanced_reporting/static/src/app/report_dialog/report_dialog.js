import { Component, onWillStart, useRef, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { Dialog } from "@web/core/dialog/dialog";
import { rpc } from "@web/core/network/rpc";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { downloadReport } from "@web/webclient/actions/reports/utils";

/**
 * Shows a session report inside the POS: the server renders the report
 * as HTML and it is displayed in a sandboxed frame in this pop-up, so the
 * POS (often an installed web app) never navigates away. The report can
 * be printed or downloaded as a PDF from the pop-up.
 */
export class PosAdvancedReportDialog extends Component {
    static template = "pos_advanced_reporting.ReportDialog";
    static components = { Dialog };
    static props = {
        title: String,
        load: Function, // async () => ({ title, html, pdf_action })
        close: Function,
    };

    setup() {
        this.notification = useService("notification");
        this.frameRef = useRef("frame");
        this.state = useState({
            loading: true,
            error: "",
            title: this.props.title,
            html: "",
            pdfAction: null,
            downloading: false,
        });
        onWillStart(() => {
            // Don't wait for the report before showing the pop-up: it
            // opens with a loading message and fills in when ready.
            this.load();
        });
    }

    async load() {
        this.state.loading = true;
        this.state.error = "";
        try {
            const result = await this.props.load();
            this.state.title = result.title || this.state.title;
            this.state.html = result.html;
            this.state.pdfAction = result.pdf_action;
        } catch (error) {
            this.state.error =
                error?.data?.message ||
                _t("The report could not be loaded. Check your connection to the server and try again.");
        } finally {
            this.state.loading = false;
        }
    }

    print() {
        const frameWindow = this.frameRef.el?.contentWindow;
        if (frameWindow) {
            frameWindow.focus();
            frameWindow.print();
        }
    }

    async downloadPdf() {
        if (!this.state.pdfAction || this.state.downloading) {
            return;
        }
        this.state.downloading = true;
        try {
            const { success, message } = await downloadReport(
                rpc,
                this.state.pdfAction,
                "pdf",
                user.context
            );
            if (!success) {
                this.notification.add(message || _t("The PDF could not be created."), {
                    type: "danger",
                });
            }
        } catch (error) {
            this.notification.add(
                error?.data?.message || _t("The PDF could not be created."),
                { type: "danger" }
            );
        } finally {
            this.state.downloading = false;
        }
    }
}
