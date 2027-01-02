import { Component, onMounted, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { loadBundle } from "@web/core/assets";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { defaultSlicers, withSelection } from "@custom_dashboard/slicer_pane";
import { DashboardWidgetCard } from "@custom_dashboard/widget_card";

// Wait for a few quick picks in a slicer before reloading the widgets.
const SLICER_DELAY = 300;

/**
 * Read-only dashboard shown on a public website page. The layout mirrors
 * the backend 12-column grid with CSS grid and stacks on small screens.
 */
export class PublicDashboard extends Component {
    static template = "custom_dashboard_website.PublicDashboard";
    static components = { DashboardWidgetCard };
    static props = { dashboardId: Number };

    setup() {
        this.state = useState({ dashboard: null, error: false, slicers: null });
        this.refreshTimer = null;
        this.slicerTimer = null;
        this.lastRequest = 0;
        onWillStart(async () => {
            await loadBundle("web.chartjs_lib");
            await this.load();
        });
        onMounted(() => {
            const minutes = this.state.dashboard?.refresh_interval;
            if (minutes > 0) {
                this.refreshTimer = setInterval(() => this.load(), minutes * 60 * 1000);
            }
        });
        onWillUnmount(() => {
            clearInterval(this.refreshTimer);
            clearTimeout(this.slicerTimer);
        });
    }

    async load() {
        const request = ++this.lastRequest;
        try {
            const dashboard = await rpc("/dashboards/data", {
                dashboard_id: this.props.dashboardId,
                slicers: this.state.slicers,
            });
            if (request !== this.lastRequest) {
                return; // a newer pick is already loading
            }
            this.state.dashboard = dashboard;
            this.state.slicers ??= defaultSlicers(dashboard.widgets);
            this.state.error = false;
        } catch {
            this.state.error = request === this.lastRequest;
        }
    }

    onSlicerChange(fieldId, selection) {
        this.state.slicers = withSelection(this.state.slicers, fieldId, selection);
        clearTimeout(this.slicerTimer);
        this.slicerTimer = setTimeout(() => this.load(), SLICER_DELAY);
    }

    get rows() {
        const widgets = this.state.dashboard?.widgets || [];
        return Math.max(...widgets.map((w) => w.y + w.h), 1);
    }

    widgetStyle(widget) {
        return `--cd-x: ${widget.x + 1}; --cd-y: ${widget.y + 1}; --cd-w: ${widget.w}; --cd-h: ${widget.h};`;
    }

    widgetData(widget) {
        return this.state.dashboard.data[widget.id];
    }

    noop() {}
}

registry.category("public_components").add("custom_dashboard_website.PublicDashboard", PublicDashboard);
