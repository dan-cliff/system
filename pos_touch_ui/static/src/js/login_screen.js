/** @odoo-module */

// The lock screen clock shows the date in words in the core ("December,
// 17, 2026"); show it as dd/mm/yyyy like every other date.

import { LoginScreen } from "@point_of_sale/app/screens/login_screen/login_screen";
import { patch } from "@web/core/utils/patch";

const { DateTime } = luxon;

patch(LoginScreen.prototype, {
    get touchDate() {
        // `time.hours` changes every second, so this stays current.
        return this.time.hours && DateTime.now().toFormat("dd/MM/yyyy");
    },
});
