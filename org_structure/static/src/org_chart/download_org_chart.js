import { download } from "@web/core/network/download";
import { registry } from "@web/core/registry";

/** Download the generated org chart, then close the wizard. */
async function downloadOrgChart(env, action) {
    env.services.ui.block();
    try {
        await download({
            url: "/web/content",
            data: {
                model: "org.chart.wizard",
                id: action.params.wizard_id,
                field: "file_data",
                filename_field: "file_name",
                download: true,
            },
        });
    } finally {
        env.services.ui.unblock();
    }
    return { type: "ir.actions.act_window_close" };
}

registry.category("actions").add("org_structure.download_org_chart", downloadOrgChart);
