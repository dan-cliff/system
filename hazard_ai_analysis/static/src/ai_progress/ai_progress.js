/** @odoo-module **/

import { Component, onWillUnmount, reactive, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";

/**
 * "AI is working" overlay (CLAUDE.md > AI functions), the same pattern as
 * Risk Management's aiProgress: a full-screen main component listing the
 * job's steps, the running one and the elapsed time.
 */
export const hazardAiProgress = reactive({
    active: false,
    title: "",
    steps: [],
    current: 0,
    startedAt: 0,

    start(title, steps) {
        this.title = title;
        this.steps = steps;
        this.current = 0;
        this.startedAt = Date.now();
        this.active = true;
    },
    next(label) {
        this.current = Math.min(this.current + 1, this.steps.length - 1);
        if (label) {
            this.steps[this.current] = label;
        }
    },
    stop() {
        this.active = false;
    },
});

class HazardAiProgressOverlay extends Component {
    static template = "hazard_ai_analysis.AiProgressOverlay";
    static props = {};

    setup() {
        this.state = useState(hazardAiProgress);
        this.clock = useState({ now: Date.now() });
        this.interval = setInterval(() => (this.clock.now = Date.now()), 1000);
        onWillUnmount(() => clearInterval(this.interval));
    }

    get elapsed() {
        const seconds = Math.max(0, Math.floor((this.clock.now - this.state.startedAt) / 1000));
        return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
    }

    stepStatus(index) {
        if (index < this.state.current) {
            return "done";
        }
        return index === this.state.current ? "active" : "todo";
    }
}

registry.category("main_components").add("hazard_ai_analysis.AiProgressOverlay", {
    Component: HazardAiProgressOverlay,
});

/**
 * "Find Hazards with AI" on the photo analysis form: saves the analysis,
 * shows the overlay, has the AI look over the photos for hazards, then
 * reloads the analysis with what it found.
 */
export class HazardAiAnalyseButton extends Component {
    static template = "hazard_ai_analysis.AnalyseButton";
    static props = { ...standardWidgetProps };

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
    }

    get analysed() {
        return this.props.record.data.state === "analysed";
    }

    async onClick() {
        const record = this.props.record;
        if (hazardAiProgress.active) {
            return;
        }
        hazardAiProgress.start("Finding hazards with AI", [
            "Saving the photo analysis",
            "Preparing the photos",
            "Asking the AI to find the safety hazards",
            "Saving the hazards found",
        ]);
        try {
            if (!(await record.save())) {
                return;
            }
            hazardAiProgress.next();
            const info = await this.orm.call(record.resModel, "get_ai_analysis_description", [[record.resId]]);
            const photos = info.photo_count === 1 ? "1 photo" : `${info.photo_count} photos`;
            hazardAiProgress.steps[1] = `Preparing ${photos} for ${info.provider}`;
            const where = info.location ? ` of ${info.location}` : "";
            hazardAiProgress.next(
                `Asking ${info.provider} to find the safety hazards in ${photos}${where}, rate their risk and recommend corrective actions`
            );
            await this.orm.call(record.resModel, "action_ai_analyse", [[record.resId]]);
            hazardAiProgress.next();
            await record.load();
            const found = record.data.finding_count;
            this.notification.add(
                found
                    ? `${info.provider} found ${found} hazard(s). Check them, then Create Hazard Reports.`
                    : `${info.provider} found no hazards in these photos.`,
                { type: "success" }
            );
        } catch (error) {
            const message =
                (error && error.data && error.data.message) ||
                (error && error.message) ||
                "Something went wrong analysing the photos.";
            this.notification.add(message, { type: "danger", sticky: true });
        } finally {
            hazardAiProgress.stop();
        }
    }
}

registry.category("view_widgets").add("hazard_ai_analyse", {
    component: HazardAiAnalyseButton,
    fieldDependencies: [
        { name: "state", type: "selection" },
        { name: "finding_count", type: "integer" },
    ],
});
