import { HrPresenceStatus } from "@hr/components/hr_presence_status/hr_presence_status";
import { HrPresenceStatusPill } from "@hr/components/hr_presence_status_pill/hr_presence_status_pill";
import { HrPresenceStatusPrivate } from "@hr/components/hr_presence_status_private/hr_presence_status_private";
import { HrPresenceStatusPrivatePill } from "@hr/components/hr_presence_status_private_pill/hr_presence_status_private_pill";
// Loaded first, so travelling wins over the usual working location of the day.
import "@hr_homeworking/components/hr_presence_status/hr_presence_status";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

const TRAVEL = "presence_travel";

const patchStatus = (travelColor) => ({
    get color() {
        return this.value === TRAVEL ? travelColor : super.color;
    },
    get icon() {
        return this.value === TRAVEL ? "fa-suitcase" : super.icon;
    },
    get label() {
        return this.value === TRAVEL ? _t("Travelling for Work") : super.label;
    },
});

patch(HrPresenceStatus.prototype, patchStatus("text-info"));
patch(HrPresenceStatusPrivate.prototype, patchStatus("text-info"));
patch(HrPresenceStatusPill.prototype, patchStatus("btn-outline-info"));
patch(HrPresenceStatusPrivatePill.prototype, patchStatus("btn-outline-info"));
