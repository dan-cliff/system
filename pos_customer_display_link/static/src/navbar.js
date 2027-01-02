import { patch } from "@web/core/utils/patch";
import { Navbar } from "@point_of_sale/app/components/navbar/navbar";

patch(Navbar.prototype, {
    /**
     * The core link starts with the POS config's base URL, which with the
     * Website app is the company website's domain - not necessarily this
     * Odoo - and then opens a "not found" page. Use the address the POS
     * is open on instead; the rest of the link (config, device, access
     * token) is unchanged.
     */
    get customerDisplayURL() {
        const url = super.customerDisplayURL;
        const baseUrl = this.pos.config._base_url || "";
        const origin = window.location.origin;
        if (baseUrl && url.startsWith(baseUrl)) {
            return origin + url.slice(baseUrl.length);
        }
        return url;
    },
});
