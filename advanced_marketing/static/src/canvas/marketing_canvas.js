import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { WorkflowCanvasAction } from "@workflow_automation/js/workflow_canvas_action";

// Modules add their own step types here, with a matching selection_add on
// advanced.marketing.step. `admin`: only offered to administrators.
const stepTypes = registry.category("advanced_marketing.step_types");
const STEP_TYPES = {
    start: { icon: "fa-flag", color: "#2A3F8F", label: _t("Start"), hidden: true },
    send_email: { icon: "fa-envelope", color: "#0A6CF0", label: _t("Send Email") },
    send_sms: { icon: "fa-mobile", color: "#14A3A3", label: _t("Send SMS") },
    condition: { icon: "fa-code-fork", color: "#8E5CF0", label: _t("Condition") },
    add_to_list: { icon: "fa-user-plus", color: "#0B8F76", label: _t("Add to List") },
    remove_from_list: { icon: "fa-user-times", color: "#8E2F7A", label: _t("Remove from List") },
    add_tag: { icon: "fa-tag", color: "#C26A00", label: _t("Add Tag") },
    create_activity: { icon: "fa-calendar-plus-o", color: "#C26A00", label: _t("Plan an Activity") },
    server_action: { icon: "fa-cogs", color: "#5B3DB8", label: _t("Run a Server Action"), admin: true },
    run_workflow: { icon: "fa-bolt", color: "#5B3DB8", label: _t("Run a Workflow"), admin: true },
    stop: { icon: "fa-stop-circle", color: "#D93A50", label: _t("Stop") },
};
Object.entries(STEP_TYPES).forEach(([key, config], index) =>
    stepTypes.add(key, config, { sequence: (index + 1) * 10 })
);

const TRIGGERS = {
    always: _t("Always"),
    opened: _t("Opened the email"),
    not_opened: _t("Did not open the email"),
    clicked: _t("Clicked a link"),
    not_clicked: _t("Did not click"),
    replied: _t("Replied"),
    not_replied: _t("Did not reply"),
    bounced: _t("Could not be delivered"),
    yes: _t("Condition met"),
    no: _t("Condition not met"),
};
const TRIGGERS_AFTER = {
    send_email: ["always", "opened", "not_opened", "clicked", "not_clicked", "replied", "not_replied", "bounced"],
    send_sms: ["always", "clicked", "not_clicked", "bounced"],
    condition: ["yes", "no"],
};
const UNITS = {
    minutes: [_t("minute"), _t("minutes")],
    hours: [_t("hour"), _t("hours")],
    days: [_t("day"), _t("days")],
    weeks: [_t("week"), _t("weeks")],
};
const STATES = { draft: _t("Draft"), running: _t("Running"), paused: _t("Paused"), stopped: _t("Stopped") };

/** Workflow Automation's visual editor, for marketing automations. */
export class MarketingCanvasAction extends WorkflowCanvasAction {
    static template = "advanced_marketing.MarketingCanvasAction";
    static flowModel = "advanced.marketing.automation";
    static stepModel = "advanced.marketing.step";
    static connectionModel = "advanced.marketing.step.connection";
    static flowField = "automation_id";
    static stepTypeCategory = "advanced_marketing.step_types";
    static flowFields = [...WorkflowCanvasAction.flowFields, "state", "participant_count"];
    static stepFields = [
        "id", "name", "step_type", "canvas_x", "canvas_y", "active", "sequence", "is_ready",
        "stat_done", "stat_waiting", "stat_failed", "stat_open_rate", "stat_click_rate",
    ];
    static connectionFields = [
        "id", "from_step_id", "to_step_id", "label", "trigger_type", "delay", "delay_unit", "sequence",
    ];
    static connectionDefaults = {};
    static connectionPanelFields = { trigger_type: "always", delay: 0, delay_unit: "days", label: "" };

    setup() {
        super.setup();
        this.dialog = useService("dialog");
        this.units = UNITS;
        Object.assign(this.state, { flowState: "draft", canEdit: false, canLaunch: false, isAdmin: false });
    }

    async loadWorkflow() {
        if (this.workflowId) {
            const [canEdit, canLaunch, isAdmin] = await Promise.all([
                this.orm.call(this.constructor.flowModel, "has_access", [[this.workflowId], "write"]),
                user.hasGroup("advanced_marketing.group_am_automation_launch"),
                user.hasGroup("advanced_marketing.group_am_admin"),
            ]);
            Object.assign(this.state, { canEdit, canLaunch, isAdmin });
        }
        return super.loadWorkflow();
    }

    onFlowLoaded(flow) {
        super.onFlowLoaded(flow);
        this.state.flowState = flow.state;
    }

    get addableStepTypes() {
        return this.stepTypes.filter((type) => !type.hidden && (!type.admin || this.state.isAdmin));
    }

    get flowStateLabel() {
        return STATES[this.state.flowState];
    }

    isMessage(step) {
        return ["send_email", "send_sms"].includes(step.step_type);
    }

    // Lines

    isConditional(conn) {
        return conn.trigger_type !== "always";
    }

    connectionLabel(conn) {
        const parts = [];
        if (conn.label) {
            parts.push(conn.label);
        } else if (this.isConditional(conn)) {
            parts.push(TRIGGERS[conn.trigger_type]);
        }
        if (conn.delay) {
            parts.push(`${conn.delay} ${UNITS[conn.delay_unit][conn.delay === 1 ? 0 : 1]}`);
        }
        return parts.join(" \u00B7 ");
    }

    stepHasCondition(step) {
        return step.step_type === "condition";
    }

    triggersFor(conn) {
        const from = this.state.steps.find((step) => step.id === conn.from_step_id);
        const triggers = TRIGGERS_AFTER[from?.step_type] || ["always"];
        return triggers.map((value) => ({ value, label: TRIGGERS[value] }));
    }

    setTrigger(value) {
        this.updateEditingConn("trigger_type", value);
        // "did not ..." can only be decided after some time
        if (value.startsWith("not_") && !this.state.editingConnection.delay) {
            this.updateEditingConn("delay", 2);
        }
    }

    setDelay(value) {
        this.updateEditingConn("delay", Math.max(0, parseInt(value) || 0));
    }

    isEntryStep(step) {
        return step.step_type === "start";
    }

    /** Flows branch: a column per step from the start, its branches below each other. */
    _autoLayout(steps, connections) {
        const byId = new Map(steps.map((step) => [step.id, step]));
        const sorted = [...steps].sort((a, b) =>
            (b.step_type === "start") - (a.step_type === "start") || a.sequence - b.sequence || a.id - b.id);
        const placed = new Set();
        let row = 0;
        const place = (step, column) => {
            placed.add(step.id);
            const rows = [];
            for (const { to_step_id: id } of connections.filter((c) => c.from_step_id === step.id)) {
                if (byId.has(id) && !placed.has(id)) {
                    rows.push(place(byId.get(id), column + 1));
                }
            }
            const own = rows.length ? (rows[0] + rows[rows.length - 1]) / 2 : row++;
            step.canvas_x = 80 + column * 380;
            step.canvas_y = 80 + own * 150;
            return own;
        };
        for (const step of sorted) {
            if (!placed.has(step.id)) {
                place(step, 0);
            }
        }
    }

    async onInputPortMouseup(ev, toStepId) {
        if (!this.state.canEdit) {
            return;
        }
        const before = new Set(this.state.connections.map((conn) => conn.id));
        await super.onInputPortMouseup(ev, toStepId);
        const added = this.state.connections.find((conn) => !before.has(conn.id));
        if (added) {
            // the server picks the first answer for a line from a condition
            await this._refreshConnections();
            this.selectConnection(added.id);
        }
    }

    async saveConnectionChanges() {
        await super.saveConnectionChanges();
        await this._refreshSteps();
    }

    async _refreshSteps() {
        const steps = await this.orm.read(
            this.constructor.stepModel,
            this.state.steps.map((step) => step.id),
            ["is_ready"]
        );
        for (const { id, is_ready } of steps) {
            this.state.steps.find((step) => step.id === id).is_ready = is_ready;
        }
    }

    // People who may only look at the flow can move around in it, not change it

    onNodeMousedown(ev, step) {
        if (this.state.canEdit) {
            return super.onNodeMousedown(ev, step);
        }
        this.state.selectedStepId = step.id;
    }

    onOutputPortMousedown(ev, stepId) {
        if (this.state.canEdit) {
            super.onOutputPortMousedown(ev, stepId);
        }
    }

    async _savePanZoom() {
        if (this.state.canEdit) {
            await super._savePanZoom();
        }
    }

    async _savePositions(steps) {
        if (this.state.canEdit) {
            await super._savePositions(steps);
        }
    }

    deleteStep(stepId) {
        const step = this.state.steps.find((candidate) => candidate.id === stepId);
        this.dialog.add(ConfirmationDialog, {
            title: _t("Delete this step?"),
            body: _t("\"%s\" and its results in this flow are deleted.", step.name),
            confirmLabel: _t("Delete"),
            confirm: () => super.deleteStep(stepId),
            cancel: () => {},
        });
    }

    async openMessage(stepId) {
        this.actionService.doAction(
            await this.orm.call(this.constructor.stepModel, "action_open_message", [stepId])
        );
    }

    // Launching

    async _callFlow(method) {
        await this.orm.call(this.constructor.flowModel, method, [[this.workflowId]]);
        await this.loadWorkflow();
    }

    launch() {
        this.dialog.add(ConfirmationDialog, {
            title: _t("Launch this flow?"),
            body: _t("Recipients start going through the flow, and its messages are really sent."),
            confirmLabel: _t("Launch"),
            confirm: async () => {
                await this._callFlow("action_launch");
                this.notification.add(_t("The flow is running."), { type: "success" });
            },
            cancel: () => {},
        });
    }

    pause() {
        return this._callFlow("action_pause");
    }

    async test() {
        this.actionService.doAction(
            await this.orm.call(this.constructor.flowModel, "action_test", [[this.workflowId]]),
            { onClose: () => this.loadWorkflow() }
        );
    }

    async openParticipants() {
        this.actionService.doAction(
            await this.orm.call(this.constructor.flowModel, "action_open_participants", [[this.workflowId]])
        );
    }
}

registry.category("actions").add("advanced_marketing.canvas", MarketingCanvasAction);
