import { registry } from "@web/core/registry";
import {
    MatchingFieldSelectorField,
    matchingFieldSelectorField,
} from "@workflow_automation/js/matching_field_selector";

// Offer the step in the visual editor, next to Create Record.
registry.category("workflow_automation.step_types").add(
    "create_checklist",
    { icon: "fa-check-square-o", color: "#14A3A3", label: "Create Checklist" },
    { sequence: 15 }
);

const RELATIONAL = ["many2one", "one2many", "many2many"];
const NUMERIC = ["integer", "float", "monetary"];
const ACCEPTED_TYPES = {
    date: ["date", "datetime"],
    datetime: ["date", "datetime"],
    integer: NUMERIC,
    float: NUMERIC,
    monetary: NUMERIC,
    boolean: ["boolean"],
    selection: ["selection", "char"],
};

/**
 * Lists the fields whose value fits the checklist field being set
 * (`field_type` / `field_relation` on the record).
 */
export class ChecklistValueFieldSelectorField extends MatchingFieldSelectorField {
    matches(fieldDef) {
        const { field_type: type, field_relation: relation } = this.props.record.data;
        if (RELATIONAL.includes(type)) {
            return RELATIONAL.includes(fieldDef.type) && fieldDef.relation === relation;
        }
        const accepted = ACCEPTED_TYPES[type];
        return accepted
            ? accepted.includes(fieldDef.type)
            : !["binary", "json", "one2many", "many2many"].includes(fieldDef.type);
    }
}

registry.category("fields").add("wf_checklist_value_field_selector", {
    ...matchingFieldSelectorField,
    component: ChecklistValueFieldSelectorField,
});
