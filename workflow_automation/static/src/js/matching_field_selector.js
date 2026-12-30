import { registry } from "@web/core/registry";
import { ModelFieldSelector } from "@web/core/model_field_selector/model_field_selector";
import { ModelFieldSelectorPopover } from "@web/core/model_field_selector/model_field_selector_popover";
import {
    FieldSelectorField,
    fieldSelectorField,
} from "@web/views/fields/field_selector/field_selector_field";

const RELATIONAL = ["many2one", "one2many", "many2many"];

/**
 * Clicking a field that can't be chosen itself opens the record it links to,
 * instead of choosing a field of the wrong kind.
 */
class MatchingFieldSelectorPopover extends ModelFieldSelectorPopover {
    static props = { ...ModelFieldSelectorPopover.props, matches: Function };

    selectField(field) {
        if (!this.props.matches(field)) {
            return this.followRelation(field);
        }
        return super.selectField(field);
    }
}

class MatchingFieldSelector extends ModelFieldSelector {
    static components = { Popover: MatchingFieldSelectorPopover };
    static props = { ...ModelFieldSelector.props, matches: Function };

    setup() {
        super.setup();
        const { open, close } = this.popover;
        const popover = this.popover;
        this.popover = {
            open: (target, props) => open(target, { ...props, matches: this.props.matches }),
            close,
            get isOpen() {
                return popover.isOpen;
            },
        };
    }
}

/**
 * Field selector for a field path that must lead to a certain kind of field.
 * It lists the fields that fit, and the links to follow to reach one on a
 * related record. Options, besides the ones of `field_selector`:
 * - relations: models a relational field may hold, e.g. ['res.users']
 * - types: other field types that fit, e.g. ['char']
 */
export class MatchingFieldSelectorField extends FieldSelectorField {
    static components = { ModelFieldSelector: MatchingFieldSelector };
    static props = {
        ...FieldSelectorField.props,
        relations: { type: Array, optional: true },
        types: { type: Array, optional: true },
    };

    matches(fieldDef) {
        return RELATIONAL.includes(fieldDef.type)
            ? (this.props.relations || []).includes(fieldDef.relation)
            : (this.props.types || []).includes(fieldDef.type);
    }

    filter(fieldDef) {
        return (
            super.filter(fieldDef) &&
            fieldDef.type !== "properties" &&
            (fieldDef.type === "many2one" || this.matches(fieldDef))
        );
    }

    get selectorProps() {
        return { ...super.selectorProps, matches: this.matches.bind(this) };
    }
}

export const matchingFieldSelectorField = {
    ...fieldSelectorField,
    component: MatchingFieldSelectorField,
    extractProps({ options }) {
        return {
            ...fieldSelectorField.extractProps(...arguments),
            relations: options.relations,
            types: options.types,
        };
    },
};

registry.category("fields").add("wf_matching_field_selector", matchingFieldSelectorField);
