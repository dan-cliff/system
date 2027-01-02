import { Component, onWillStart, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { serializeDate, serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { SelectMenu } from "@web/core/select_menu/select_menu";
import { useService } from "@web/core/utils/hooks";
import { Record } from "@web/model/record";
import { Field } from "@web/views/fields/field";

const NAME = { display_name: { name: "display_name", type: "char", string: "Name", readonly: true } };

/** One field that is being changed: what to do with it, and the new value. */
class BulkUpdateRow extends Component {
    static template = "bulk_update.Row";
    static components = { Record, Field };
    static props = { row: Object, resModel: String, context: Object, remove: Function };

    setup() {
        const { info } = this.props.row;
        this.fields = {
            [info.name]: {
                name: info.name, type: info.type, string: info.string, relation: info.relation || undefined,
                selection: info.selection, domain: info.domain, readonly: false, required: false,
            },
        };
        this.activeFields = {
            [info.name]: info.type === "many2many"
                ? { related: { fields: NAME, activeFields: NAME } }
                : {},
        };
        this.values = { [info.name]: info.type === "many2many" ? [] : info.type === "integer" || info.type === "float" ? 0 : false };
    }

    get modes() {
        const { info } = this.props.row;
        if (info.type === "many2many") {
            return [["add", _t("Add")], ["remove", _t("Remove")], ["set", _t("Replace all with")], ["clear", _t("Clear")]];
        }
        if (info.type === "boolean" || info.required) {
            return [["set", _t("Set to")]];
        }
        return [["set", _t("Set to")], ["clear", _t("Clear")]];
    }

    /** What the input needs on top of the usual. */
    get fieldProps() {
        const { info } = this.props.row;
        const props = {};
        if (info.widget) {
            props.type = info.widget;
        } else if (info.type === "many2many") {
            props.type = "many2many_tags";
        }
        if (["date", "datetime"].includes(info.type) && !info.widget) {
            props.numeric = true;
        }
        if (info.relation && !info.widget) {
            props.canCreate = false;
            props.canQuickCreate = false;
            props.canCreateEdit = false;
            props.domain = info.domain;
        }
        return props;
    }

    /** Keeps the record of the input, to read its value from when updating. */
    register(record) {
        this.props.row.record = record;
        return true;
    }
}

export class BulkUpdateDialog extends Component {
    static template = "bulk_update.Dialog";
    static components = { Dialog, SelectMenu, BulkUpdateRow };
    static props = {
        close: Function, resModel: String, resIds: Array, viewId: [Number, Boolean], context: Object, onUpdated: Function,
    };

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = useState({ fields: [], rows: [], saving: false });
        onWillStart(async () => {
            this.state.fields = await this.orm.call("bulk.update", "get_fields", [
                this.props.resModel, this.props.resIds, this.props.viewId,
            ]);
        });
    }

    get title() {
        const count = this.props.resIds.length;
        return count === 1 ? _t("Update 1 record") : _t("Update %s records", count);
    }

    get choices() {
        const used = this.state.rows.map((row) => row.info.name);
        return this.state.fields
            .filter((info) => !used.includes(info.name))
            .map((info) => ({ value: info.name, label: info.string }));
    }

    add(name) {
        const info = this.state.fields.find((candidate) => candidate.name === name);
        if (info) {
            this.state.rows.push({ info, mode: info.type === "many2many" ? "add" : "set", record: null });
        }
    }

    remove(row) {
        this.state.rows.splice(this.state.rows.findIndex((candidate) => candidate.info.name === row.info.name), 1);
    }

    valueOf({ info, mode, record }) {
        if (mode === "clear") {
            return false;
        }
        const value = record.data[info.name];
        switch (info.type) {
            case "many2one":
                return value ? value.id : false;
            case "many2many":
                return [...value.currentIds];
            case "date":
                return value ? serializeDate(value) : false;
            case "datetime":
                return value ? serializeDateTime(value) : false;
        }
        return value;
    }

    isEmpty(info, value) {
        return Array.isArray(value) ? !value.length : !["boolean", "integer", "float"].includes(info.type) && !value;
    }

    async update() {
        const changes = [];
        for (const row of this.state.rows) {
            if (row.mode !== "clear") {
                // takes in what is still being typed
                const proms = [];
                row.record.model.bus.trigger("NEED_LOCAL_CHANGES", { proms });
                await Promise.all(proms);
                if (row.record.isFieldInvalid(row.info.name)) {
                    return this.notification.add(_t("%s: this is not a valid value.", row.info.string), { type: "danger" });
                }
            }
            const value = this.valueOf(row);
            if (row.mode !== "clear" && this.isEmpty(row.info, value)) {
                return this.notification.add(
                    row.info.required || row.info.type === "many2many"
                        ? _t("%s: choose a value first.", row.info.string)
                        : _t("%s: choose a value first, or pick Clear to empty it.", row.info.string),
                    { type: "warning" }
                );
            }
            changes.push({ name: row.info.name, mode: row.mode, value });
        }
        this.state.saving = true;
        try {
            const { updated, skipped } = await this.orm.call(
                "bulk.update", "apply", [this.props.resModel, this.props.resIds, changes, this.props.viewId],
                { context: this.props.context });
            if (updated) {
                this.notification.add(updated === 1 ? _t("1 record updated.") : _t("%s records updated.", updated), { type: "success" });
            }
            if (skipped.length) {
                const names = skipped.slice(0, 5).map(({ name, reason }) => `${name} (${reason})`).join("; ");
                const more = skipped.length > 5 ? _t(" and %s more", skipped.length - 5) : "";
                this.notification.add(_t("Not fully updated: %s", names) + more, { type: "warning", sticky: true });
            }
            if (updated) {
                await this.props.onUpdated();
                this.props.close();
            }
        } finally {
            this.state.saving = false;
        }
    }
}
