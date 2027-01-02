import { Component, useState } from "@odoo/owl";
import { DateTimeInput } from "@web/core/datetime/datetime_input";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { _t } from "@web/core/l10n/translation";

const { DateTime } = luxon;
// Show a search box from this many values.
const SEARCH_FROM = 8;

/** What the slicers are set to when a dashboard opens: `{field id: selection}`. */
export function defaultSlicers(widgets) {
    const slicers = {};
    for (const field of slicerFields(widgets)) {
        if (field.default) {
            slicers[field.id] = field.default;
        }
    }
    return slicers;
}

/** Every filter offered by the slicers among `widgets`. */
export function slicerFields(widgets) {
    return widgets.flatMap((widget) => widget.slicer_fields || []);
}

/** `slicers` with the pick for one field changed, or removed when empty. */
export function withSelection(slicers, fieldId, selection) {
    const result = { ...slicers };
    if (selection) {
        result[fieldId] = selection;
    } else {
        delete result[fieldId];
    }
    return result;
}

/**
 * The body of a slicer widget: one filter per field. It keeps no picks
 * itself; `onChange(fieldId, selection)` hands them to the dashboard, with
 * `null` to clear a field.
 */
export class SlicerPane extends Component {
    static template = "custom_dashboard.SlicerPane";
    static components = { DateTimeInput, Dropdown, DropdownItem };
    static props = {
        fields: Array,
        data: Object,
        slicers: Object,
        onChange: Function,
    };

    setup() {
        // Text typed in each field's search box.
        this.state = useState({ search: {} });
        // Numbers being typed, so a reload of the slicer does not wipe them.
        this.drafts = {};
    }

    get visibleFields() {
        return this.props.fields.filter((field) => this.fieldData(field) && !this.fieldData(field).hidden);
    }

    fieldData(field) {
        return this.props.data.fields?.[field.id];
    }

    selection(field) {
        return this.props.slicers[field.id];
    }

    // Separate values ------------------------------------------------------
    values(field) {
        return this.selection(field)?.values || [];
    }

    isPicked(field, option) {
        return this.values(field).includes(option.value);
    }

    hasSearch(field) {
        return field.control !== "buttons" && this.fieldData(field).options.length >= SEARCH_FROM;
    }

    options(field) {
        const options = this.fieldData(field).options;
        const term = (this.state.search[field.id] || "").trim().toLowerCase();
        return term && this.hasSearch(field)
            ? options.filter((option) => option.label.toLowerCase().includes(term))
            : options;
    }

    summary(field) {
        const picked = this.fieldData(field).options.filter((option) => this.isPicked(field, option));
        const count = this.values(field).length;
        if (!count) {
            return _t("All");
        }
        return count <= 2 && picked.length === count
            ? picked.map((option) => option.label).join(", ")
            : _t("%s selected", count);
    }

    toggle(field, option) {
        const picked = this.isPicked(field, option);
        let values;
        if (field.single) {
            values = picked ? [] : [option.value];
        } else {
            values = this.values(field).filter((value) => value !== option.value);
            if (!picked) {
                values.push(option.value);
            }
        }
        this.props.onChange(field.id, values.length ? { values } : null);
    }

    onDropdownToggled(field, isOpen) {
        if (!isOpen && this.state.search[field.id]) {
            this.state.search[field.id] = "";
        }
    }

    // Dates and numbers ----------------------------------------------------
    onPeriodChange(field, ev) {
        const period = ev.target.value;
        if (period === "custom") {
            return;
        }
        this.props.onChange(field.id, period ? { period } : null);
    }

    periodValue(field) {
        const selection = this.selection(field);
        return selection?.period || (selection ? "custom" : "");
    }

    dateValue(field, side) {
        const value = this.selection(field)?.[side];
        return value ? DateTime.fromISO(value) : false;
    }

    onDateChange(field, side, date) {
        this.setBound(field, side, date ? date.toISODate() : null);
    }

    numberValue(field, side) {
        return this.drafts[`${field.id}_${side}`] ?? this.selection(field)?.[side] ?? "";
    }

    onNumberInput(field, side, ev) {
        this.drafts[`${field.id}_${side}`] = ev.target.value;
    }

    onNumberChange(field, side, ev) {
        delete this.drafts[`${field.id}_${side}`];
        const value = ev.target.value.trim() === "" ? null : Number(ev.target.value);
        this.setBound(field, side, Number.isFinite(value) ? value : null);
    }

    setBound(field, side, value) {
        const { from = null, to = null } = this.selection(field) || {};
        const bounds = { from, to, [side]: value };
        const set = Object.fromEntries(Object.entries(bounds).filter(([, bound]) => bound !== null));
        this.props.onChange(field.id, Object.keys(set).length ? set : null);
    }

    clear(field) {
        this.props.onChange(field.id, null);
    }
}
