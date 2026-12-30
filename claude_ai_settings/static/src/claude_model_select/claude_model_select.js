import { Component, useEffect, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

/**
 * Claude Model picker: every time the field loads (and whenever the Claude
 * key on the page changes) it asks the server for the models Claude offers
 * right now, so the list is never out of date.
 */
export class ClaudeModelSelect extends Component {
    static template = "claude_ai_settings.ClaudeModelSelect";
    static props = { ...standardFieldProps };

    setup() {
        this.orm = useService("orm");
        this.state = useState({ loading: true, models: [], error: false });
        this.request = 0;
        useEffect(
            (apiKey) => {
                this.load(apiKey);
            },
            () => [this.props.record.data.claude_api_key || ""]
        );
    }

    get value() {
        return this.props.record.data[this.props.name] || "";
    }

    /** The live list, plus the saved model when Claude no longer lists it. */
    get options() {
        const options = this.state.models.map((m) => ({ id: m.id, name: m.name }));
        if (this.value && !this.state.models.some((m) => m.id === this.value)) {
            options.unshift({
                id: this.value,
                name: this.state.loading
                    ? this.value
                    : _t("%s (not offered by Claude for this key)", this.value),
            });
        }
        return options;
    }

    async load(apiKey = this.props.record.data.claude_api_key || "") {
        const request = ++this.request;
        this.state.loading = true;
        this.state.error = false;
        try {
            const result = await this.orm.call("res.config.settings", "claude_ai_list_models", [], {
                api_key: apiKey || false,
            });
            if (request !== this.request) {
                return;
            }
            this.state.models = result.models;
            this.state.error = result.error;
        } catch {
            if (request === this.request) {
                this.state.models = [];
                this.state.error = _t("The models could not be loaded from Claude. Please try again.");
            }
        } finally {
            if (request === this.request) {
                this.state.loading = false;
            }
        }
    }

    onChange(ev) {
        this.props.record.update({ [this.props.name]: ev.target.value || false });
    }
}

export const claudeModelSelect = {
    component: ClaudeModelSelect,
    displayName: _t("Claude Model (live list)"),
    supportedTypes: ["char"],
};

registry.category("fields").add("claude_model_select", claudeModelSelect);
