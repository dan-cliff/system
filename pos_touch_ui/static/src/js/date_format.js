/** @odoo-module */

// Receipts print dates through `formatDateOrTime`, which in the core
// follows the browser's locale (e.g. 12/17/2026 in a US browser). Our
// house rule is dd/mm/yyyy and dd/mm/yyyy HH:MM everywhere.

import { Base } from "@point_of_sale/app/models/related_models/base";
import { patch } from "@web/core/utils/patch";

patch(Base.prototype, {
    formatDateOrTime(field, type = "datetime") {
        const value = this[field];
        if (!value?.toFormat) {
            return super.formatDateOrTime(...arguments);
        }
        return value.toFormat(type === "date" ? "dd/MM/yyyy" : "dd/MM/yyyy HH:mm");
    },
});
