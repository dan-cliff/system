/* global Sha1 */

import { _t } from "@web/core/l10n/translation";
import { browser } from "@web/core/browser/browser";
import { patch } from "@web/core/utils/patch";
import { scanBarcode } from "@web/core/barcode/barcode_dialog";
import { isBarcodeScannerSupported } from "@web/core/barcode/barcode_video_scanner";
import { LoginScreen } from "@point_of_sale/app/screens/login_screen/login_screen";

// Where web's barcode scanner (CropOverlay) remembers its crop frame.
const CROP_STORAGE_KEY = "o-barcode-scanner-overlay";

patch(LoginScreen.prototype, {
    /**
     * The barcode button next to the PIN field: scan the employee badge
     * with the camera and sign in as that employee. The badge stands in
     * for the PIN (something you have instead of something you know), so
     * no PIN is asked. Only employees who can use this register (the ones
     * pos_hr loads with a role) are accepted.
     */
    async scanEmployeeBadge() {
        if (!isBarcodeScannerSupported()) {
            this.pos.notification.add(
                _t("This device has no camera the browser can use to scan your badge."),
                { type: "warning" }
            );
            return;
        }
        let code;
        // Odoo's scanner only reads inside its crop frame, a thin strip
        // made for line barcodes that a square QR code doesn't fit in. Open
        // it on the whole camera picture (the saved corner is clamped to the
        // video size), and give back the cashier's own frame afterwards.
        const savedCrop = browser.localStorage.getItem(CROP_STORAGE_KEY);
        browser.localStorage.setItem(CROP_STORAGE_KEY, JSON.stringify({ x: 1e6, y: 1e6 }));
        try {
            // Tablets and touchscreens: the front camera, so the badge can
            // be held up to the screen; phones: the back camera.
            code = await scanBarcode(this.env, this.ui.isSmall ? "environment" : "user");
        } catch (error) {
            this.pos.notification.add(
                error?.message || _t("The camera could not be started."),
                { type: "danger" }
            );
            return;
        } finally {
            if (savedCrop === null) {
                browser.localStorage.removeItem(CROP_STORAGE_KEY);
            } else {
                browser.localStorage.setItem(CROP_STORAGE_KEY, savedCrop);
            }
        }
        code = (code || "").trim();
        if (!code) {
            return;
        }
        const employee = this.pos.models["hr.employee"].find(
            (emp) => emp._role && emp._barcode && emp._barcode === Sha1.hash(code)
        );
        if (!employee) {
            this.pos.notification.add(_t("No employee who can use this register has this badge."), {
                type: "warning",
                title: _t("Badge not recognised"),
            });
            return;
        }
        if (!this.pos.canLoginCashier(employee)) {
            return;
        }
        this.state.pin = "";
        this.selectOneCashier(employee);
    },
});
