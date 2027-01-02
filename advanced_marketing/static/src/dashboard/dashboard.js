import { Component, onMounted, onWillStart, onWillUnmount, useRef, useState } from "@odoo/owl";
import { loadBundle } from "@web/core/assets";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

/** Marketing Manager's home screen: results of the last 30 days and what comes next. */
export class MarketingDashboard extends Component {
    static template = "advanced_marketing.Dashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({ data: null });
        this.canvas = useRef("chart");
        onWillStart(async () => {
            const [data] = await Promise.all([
                this.orm.call("advanced.marketing.dashboard", "get_data", []),
                loadBundle("web.chartjs_lib"),
            ]);
            this.state.data = data;
        });
        onMounted(() => this.renderChart());
        onWillUnmount(() => this.chart?.destroy());
    }

    get kpis() {
        const kpis = this.state.data.kpis;
        return [
            { key: "sent", label: _t("Messages Sent"), value: kpis.sent, note: _t("%(emails)s emails, %(texts)s texts", kpis) },
            { key: "open", label: _t("Opened"), value: `${kpis.open_rate}%`, note: _t("of emails") },
            { key: "click", label: _t("Clicked"), value: `${kpis.click_rate}%`, note: _t("of all messages") },
            { key: "bounce", label: _t("Bounced"), value: `${kpis.bounce_rate}%`, note: _t("%s%% unsubscribed", kpis.unsubscribe_rate) },
            { key: "contacts", label: _t("Contacts"), value: kpis.contacts, note: _t("%s drafts waiting", kpis.drafts) },
        ];
    }

    renderChart() {
        if (!this.canvas.el || !window.Chart) {
            return;
        }
        const { labels, email, sms } = this.state.data.chart;
        const line = (label, data, color, fill) => ({
            label, data, borderColor: color, backgroundColor: fill, pointRadius: 0, pointHitRadius: 12,
            borderWidth: 2, fill: true, tension: 0.3,
        });
        this.chart = new window.Chart(this.canvas.el, {
            type: "line",
            data: {
                labels,
                datasets: [
                    line(_t("Emails"), email, "#0A6CF0", "rgba(59, 184, 255, 0.18)"),
                    line(_t("Texts"), sms, "#14A3A3", "rgba(20, 201, 165, 0.16)"),
                ],
            },
            options: {
                maintainAspectRatio: false,
                interaction: { mode: "index", intersect: false },
                plugins: { legend: { position: "top", align: "end", labels: { usePointStyle: true } } },
                scales: {
                    y: { beginAtZero: true, ticks: { precision: 0 } },
                    x: { grid: { display: false }, ticks: { maxRotation: 0, autoSkip: true, maxTicksLimit: 6 } },
                },
            },
        });
    }

    open(xmlid) {
        this.action.doAction(`advanced_marketing.${xmlid}`);
    }

    openRecord(model, id) {
        this.action.doAction({ type: "ir.actions.act_window", res_model: model, res_id: id, views: [[false, "form"]] });
    }

    newMailing(channel) {
        this.action.doAction({
            type: "ir.actions.act_window", res_model: "advanced.marketing.mailing", views: [[false, "form"]],
            context: { default_channel: channel },
        });
    }
}

registry.category("actions").add("advanced_marketing.dashboard", MarketingDashboard);
