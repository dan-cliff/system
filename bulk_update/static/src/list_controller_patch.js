import { useEffect, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { rpcBus } from "@web/core/network/rpc";
import { patch } from "@web/core/utils/patch";
import { ListController } from "@web/views/list/list_controller";
import { BulkUpdateDialog } from "./bulk_update_dialog";

// Whether a model has fields to update, asked once per model and form
let known = {};
rpcBus.addEventListener("CLEAR-CACHES", () => (known = {}));

// "Bulk Update" on every list, for the selected records.
patch(ListController.prototype, {
    setup() {
        super.setup(...arguments);
        this.bulkUpdate = useState({ available: false });
        useEffect(
            (selected) => {
                if (selected && !this.bulkUpdate.available) {
                    this.checkBulkUpdate();
                }
            },
            () => [Boolean(this.hasSelectedRecords)]
        );
    },

    /** The form this list opens: its fields and conditions decide what can be changed. */
    get bulkUpdateFormId() {
        const form = (this.env.config.views || []).find(([, type]) => type === "form");
        return (form && form[0]) || false;
    },

    async checkBulkUpdate() {
        if (this.env.inDialog || this.props.readonly || this.activeActions.edit === false) {
            return;
        }
        const { resModel } = this.props;
        const key = `${resModel},${this.bulkUpdateFormId}`;
        known[key] ||= this.orm.silent
            .call("bulk.update", "has_fields", [resModel, this.bulkUpdateFormId])
            .catch(() => false);
        this.bulkUpdate.available = await known[key];
    },

    async onClickBulkUpdate() {
        this.dialogService.add(BulkUpdateDialog, {
            resModel: this.props.resModel,
            resIds: await this.model.root.getResIds(true),
            viewId: this.bulkUpdateFormId,
            context: this.props.context,
            onUpdated: () => this.model.load(),
        });
    },

    // On a phone the button is in the Actions menu
    getStaticActionMenuItems() {
        return {
            ...super.getStaticActionMenuItems(...arguments),
            bulkUpdate: {
                isAvailable: () => this.env.isSmall && this.bulkUpdate.available,
                sequence: 5,
                icon: "fa fa-pencil-square-o",
                description: _t("Bulk Update"),
                callback: () => this.onClickBulkUpdate(),
            },
        };
    },
});
