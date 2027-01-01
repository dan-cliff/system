import { onWillStart } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { ConnectionLostError } from "@web/core/network/rpc";
import { OpeningControlPopup } from "@point_of_sale/app/components/popups/opening_control_popup/opening_control_popup";

/** Adds an Event to pick when opening the register. */
patch(OpeningControlPopup.prototype, {
    setup() {
        super.setup(...arguments);
        this.state.emEvents = [];
        this.state.emEventId = "";
        onWillStart(async () => {
            try {
                const { events, current } = await this.pos.data.call("pos.session", "em_get_events", [
                    this.pos.session.id,
                ]);
                this.state.emEvents = events;
                this.state.emEventId = current && events.some((e) => e.id === current) ? String(current) : "";
                this.emSavedEventId = this.state.emEventId;
            } catch (error) {
                // Never keep the register from opening: the event can be set on the session later.
                console.warn("Could not load the events", error);
            }
        });
    },
    async confirm() {
        if (this.state.emEventId !== (this.emSavedEventId || "")) {
            try {
                await this.pos.data.call("pos.session", "em_set_event", [
                    this.pos.session.id,
                    Number(this.state.emEventId) || false,
                ]);
                this.emSavedEventId = this.state.emEventId;
            } catch (error) {
                // Opening the register itself then says it is offline.
                if (!(error instanceof ConnectionLostError)) {
                    throw error;
                }
            }
        }
        return super.confirm(...arguments);
    },
});
