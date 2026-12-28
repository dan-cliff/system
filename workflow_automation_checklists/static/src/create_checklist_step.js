import { registry } from "@web/core/registry";
import {
    FieldSelectorField,
    fieldSelectorField,
} from "@web/views/fields/field_selector/field_selector_field";

// Offer the step in the visual editor, next to Create Record.
registry.category("workflow_automation.step_types").add(
    "create_checklist",
    { icon: "fa-check-square-o", color: "#14A3A3", label: "Create Checklist" },
    { sequence: 15 }
);

const RELATIONAL = ["many2one", "one2many", "many2many"];

/**
 * Field selector that only lists the fields whose value fits the target field
 * (`field_type` / `field_relation` on the record), plus the links to follow to
 * reach one on a related record.
 */
export class MatchingFieldSelectorField extends FieldSelectorField {
    filter(fieldDef) {
        if (!super.filter(fieldDef) || fieldDef.type === "properties") {
            return false;
        }
        if (fieldDef.type === "many2one") {
            return true;
        }
        const { field_type: type, field_relation: relation } = this.props.record.data;
        if (RELATIONAL.includes(type)) {
            return RELATIONAL.includes(fieldDef.type) && fieldDef.relation === relation;
        }
        const accepted = {
            date: ["date", "datetime"],
            datetime: ["date", "datetime"],
            integer: ["integer", "float", "monetary"],
            float: ["integer", "float", "monetary"],
            monetary: ["integer", "float", "monetary"],
            boolean: ["boolean"],
            selection: ["selection", "char"],
        }[type];
        return accepted
            ? accepted.includes(fieldDef.type)
            : !["binary", "json", "one2many", "many2many"].includes(fieldDef.type);
    }
}

registry.category("fields").add("wf_matching_field_selector", {
    ...fieldSelectorField,
    component: MatchingFieldSelectorField,
});
