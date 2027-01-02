import { Component, onMounted, onPatched, onWillUnmount, useEffect, useRef, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useBus, useService } from "@web/core/utils/hooks";
import { useRecordObserver } from "@web/model/relational_model/utils";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { BLOCKS, DEFAULT_SETTINGS, FONTS, MERGE_TAGS, NETWORKS, STYLE_FIELDS } from "./blocks";

const clone = (value) => JSON.parse(JSON.stringify(value));
const newId = () => `b${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
const HISTORY = 50;

function readFile(file) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result.split(",")[1]);
        reader.onerror = () => reject(reader.error);
        reader.readAsDataURL(file);
    });
}

/** HTML in a frame that can't run scripts or touch the page around it. */
export class HtmlFrame extends Component {
    static template = "advanced_marketing.HtmlFrame";
    static props = { html: String, title: String, fit: { type: Boolean, optional: true }, class: { type: String, optional: true } };

    setup() {
        this.frame = useRef("frame");
    }

    onLoad() {
        const frame = this.frame.el;
        if (this.props.fit && frame?.contentDocument) {
            frame.style.height = `${Math.max(30, frame.contentDocument.documentElement.scrollHeight)}px`;
        }
    }
}

/** Text that is typed straight into the email. */
export class InlineText extends Component {
    static template = "advanced_marketing.InlineText";
    static props = { value: String, rich: Boolean, onChange: Function, style: { type: String, optional: true }, label: String, register: Function };

    setup() {
        this.root = useRef("root");
        const sync = () => {
            const el = this.root.el;
            if (el && this.read() !== this.props.value && document.activeElement !== el) {
                // html blocks were cleaned by the server when saved (design.py _clean)
                this.props.rich ? (el.innerHTML = this.props.value) : (el.innerText = this.props.value);
            }
        };
        onMounted(() => {
            sync();
            this.props.register(this);
        });
        onPatched(sync);
        onWillUnmount(() => this.props.register(null, this));
    }

    read() {
        return this.props.rich ? this.root.el.innerHTML : this.root.el.innerText.replace(/\n$/, "");
    }

    changed() {
        this.props.onChange(this.read());
    }

    onPaste(ev) {
        // without the formatting of where it came from
        ev.preventDefault();
        document.execCommand("insertText", false, ev.clipboardData.getData("text/plain"));
    }

    command(name, value = null) {
        this.root.el.focus();
        if (this.range) {
            const selection = window.getSelection();
            selection.removeAllRanges();
            selection.addRange(this.range);
        }
        document.execCommand(name, false, value);
        this.changed();
    }

    /** Buttons take the focus away: remember where the cursor was. */
    saveRange() {
        const selection = window.getSelection();
        if (selection.rangeCount && this.root.el?.contains(selection.anchorNode)) {
            this.range = selection.getRangeAt(0).cloneRange();
        }
    }
}

/** The blocks of the email or of one column. */
export class BlockList extends Component {
    static template = "advanced_marketing.BlockList";
    static components = { InlineText, HtmlFrame };
    static props = { blocks: Array, container: String, designer: Object };

    setup() {
        this.designer = this.props.designer;
        this.state = useState(this.designer.state);
        this.types = BLOCKS;
        this.networks = NETWORKS;
        this.root = useRef("root");
    }

    blockStyle(block) {
        const side = block.type === "image" && !block.padding ? 0 : Math.min(24, Math.max(block.padding ?? 16, 12));
        return `padding:${block.padding ?? 16}px ${side}px;text-align:${block.align || "left"};` +
            (block.background_color ? `background-color:${block.background_color};` : "");
    }

    onDragOver(ev) {
        const drag = this.designer.drag;
        if (!drag || (this.props.container !== "root" && ["columns", "footer"].includes(drag.type))) {
            return;
        }
        ev.preventDefault();
        ev.stopPropagation();
        const items = [...this.root.el.children].filter((el) => el.dataset.blockId);
        let index = items.findIndex((el) => {
            const box = el.getBoundingClientRect();
            return ev.clientY < box.top + box.height / 2;
        });
        if (index < 0) {
            index = items.length;
        }
        const drop = this.state.drop;
        if (drop?.container !== this.props.container || drop.index !== index) {
            this.state.drop = { container: this.props.container, index };
        }
    }

    onDrop(ev) {
        if (this.designer.drag && this.state.drop) {
            ev.preventDefault();
            ev.stopPropagation();
            this.designer.drop();
        }
    }

    isDrop(index) {
        const drop = this.state.drop;
        return drop?.container === this.props.container && drop.index === index;
    }
}
BlockList.components.BlockList = BlockList;

export class EmailDesigner extends Component {
    static template = "advanced_marketing.EmailDesigner";
    static components = { BlockList, HtmlFrame };
    static props = { ...standardFieldProps };

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.palette = Object.entries(BLOCKS).map(([type, config]) => ({ type, ...config }));
        this.types = BLOCKS;
        this.networks = NETWORKS;
        this.styleFields = STYLE_FIELDS;
        this.mergeTags = MERGE_TAGS;
        this.state = useState({
            design: { settings: {}, blocks: [] }, selected: null, tab: "add", drop: null,
            mode: "edit", preview: "", templates: null, linkOpen: false, uploading: false,
            canUndo: false, canRedo: false,
        });
        this.history = [];
        this.future = [];
        this.inline = null;
        this.drag = null;
        this.written = null;

        useRecordObserver((record) => {
            const value = JSON.stringify(record.data[this.props.name] || null);
            if (value !== this.written) {
                this.load(JSON.parse(value), value);
            }
        });
        const { bus } = this.props.record.model;
        useBus(bus, "NEED_LOCAL_CHANGES", ({ detail }) => detail.proms.push(this.commit()));
        useBus(bus, "WILL_SAVE_URGENTLY", () => this.commit());
        onWillUnmount(() => clearTimeout(this.timer));
        useEffect(
            (readonly) => {
                if (readonly) {
                    this.showPreview("desktop");
                } else if (this.state.mode !== "edit") {
                    this.state.mode = "edit";
                }
            },
            () => [this.props.readonly, this.props.record.resId]
        );
    }

    // ------------------------------------------------------------
    // Reading and saving
    // ------------------------------------------------------------

    load(design, value) {
        this.written = value;
        design = design || {};
        this.state.design = {
            version: 1,
            settings: { ...DEFAULT_SETTINGS, ...(design.settings || {}) },
            blocks: this.withIds(design.blocks || []),
        };
        this.snapshot = JSON.stringify(this.state.design);
        this.history = [];
        this.future = [];
        this.state.canUndo = this.state.canRedo = false;
        if (!this.find(this.state.selected)) {
            this.state.selected = null;
        }
        if (this.props.readonly) {
            this.showPreview("desktop");
        }
    }

    withIds(blocks) {
        return blocks.map((block) => ({
            ...block,
            id: block.id || newId(),
            ...(block.columns ? { columns: block.columns.map((c) => ({ blocks: this.withIds(c.blocks || []) })) } : {}),
        }));
    }

    /**
     * Call after every change of state.design.
     *
     * @param {string|null} what the value that changed: typing (or sliding) on
     *  in the same one makes one step of undo, every other change its own
     */
    changed(what = null) {
        const now = JSON.stringify(this.state.design);
        if (now === this.snapshot) {
            return;
        }
        const quick = what && what === this.lastWhat && Date.now() - this.lastChange < 600;
        if (!quick || !this.history.length) {
            this.history.push(this.snapshot);
            this.history.splice(0, this.history.length - HISTORY);
        }
        this.lastChange = Date.now();
        this.lastWhat = what;
        this.snapshot = now;
        this.future = [];
        this.touch();
    }

    touch() {
        this.state.canUndo = Boolean(this.history.length);
        this.state.canRedo = Boolean(this.future.length);
        this.dirty = true;
        this.props.record.model.bus.trigger("FIELD_IS_DIRTY", true);
        clearTimeout(this.timer);
        this.timer = setTimeout(() => this.commit(), 500);
    }

    async commit() {
        clearTimeout(this.timer);
        if (this.dirty && !this.props.readonly) {
            this.dirty = false;
            this.written = JSON.stringify(this.state.design);
            await this.props.record.update({ [this.props.name]: JSON.parse(this.written) });
            this.props.record.model.bus.trigger("FIELD_IS_DIRTY", false);
        }
    }

    undo() {
        this.travel(this.history, this.future);
    }

    redo() {
        this.travel(this.future, this.history);
    }

    travel(from, to) {
        if (from.length) {
            to.push(this.snapshot);
            this.snapshot = from.pop();
            this.state.design = JSON.parse(this.snapshot);
            this.lastWhat = null;
            if (!this.find(this.state.selected)) {
                this.select(null);
            }
            this.touch();
        }
    }

    // ------------------------------------------------------------
    // Blocks
    // ------------------------------------------------------------

    /** The list of a container: "root" or "<block id>:<column>". */
    blocksOf(container) {
        if (container === "root") {
            return this.state.design.blocks;
        }
        const [id, column] = container.split(":");
        return this.state.design.blocks.find((block) => block.id === id).columns[column].blocks;
    }

    find(id) {
        const search = (blocks, container) => {
            for (const [index, block] of blocks.entries()) {
                if (block.id === id) {
                    return { block, index, container, blocks };
                }
                for (const [column, { blocks: inner }] of (block.columns || []).entries()) {
                    const found = search(inner, `${block.id}:${column}`);
                    if (found) {
                        return found;
                    }
                }
            }
        };
        return id ? search(this.state.design.blocks, "root") : undefined;
    }

    get selectedBlock() {
        return this.find(this.state.selected)?.block;
    }

    select(id) {
        if (this.props.readonly) {
            return;
        }
        this.state.selected = id;
        this.state.linkOpen = false;
        this.state.tab = id ? "edit" : this.state.tab === "edit" ? "add" : this.state.tab;
    }

    make(type) {
        return { id: newId(), type, ...clone(BLOCKS[type].defaults) };
    }

    /** From the palette without dragging: below the selected block, above the footer. */
    add(type) {
        const block = this.make(type);
        const found = this.find(this.state.selected);
        if (found && !(found.container !== "root" && ["columns", "footer"].includes(type))) {
            found.blocks.splice(found.index + (found.block.type === "footer" ? 0 : 1), 0, block);
        } else {
            const blocks = this.state.design.blocks;
            const footer = blocks.findIndex((candidate) => candidate.type === "footer");
            blocks.splice(footer < 0 || type === "footer" ? blocks.length : footer, 0, block);
        }
        this.changed();
        this.select(block.id);
    }

    move(id, step) {
        const { blocks, index } = this.find(id);
        const target = index + step;
        if (target >= 0 && target < blocks.length) {
            blocks.splice(target, 0, ...blocks.splice(index, 1));
            this.changed();
        }
    }

    remove(id) {
        const { blocks, index } = this.find(id);
        blocks.splice(index, 1);
        this.select(null);
        this.changed();
    }

    duplicate(id) {
        const { block, blocks, index } = this.find(id);
        const renew = (source) => ({
            ...source, id: newId(),
            ...(source.columns ? { columns: source.columns.map((c) => ({ blocks: c.blocks.map(renew) })) } : {}),
        });
        const copy = renew(clone(block));
        blocks.splice(index + 1, 0, copy);
        this.changed();
        this.select(copy.id);
    }

    set(target, name, value) {
        target[name] = value;
        this.changed(`${target.id || "settings"}.${name}`);
    }

    setColumns(block, count) {
        while (block.columns.length < count) {
            block.columns.push({ blocks: [] });
        }
        // nothing gets lost: what was in a removed column moves to the last one kept
        for (const removed of block.columns.splice(count)) {
            block.columns[count - 1].blocks.push(...removed.blocks);
        }
        this.changed();
    }

    // ------------------------------------------------------------
    // Dragging
    // ------------------------------------------------------------

    startDrag(ev, drag) {
        this.drag = drag;
        ev.stopPropagation();
        ev.dataTransfer.effectAllowed = "copyMove";
        ev.dataTransfer.setData("text/plain", "");
    }

    endDrag() {
        this.drag = null;
        this.state.drop = null;
    }

    drop() {
        const { container, index } = this.state.drop;
        const drag = this.drag;
        this.endDrag();
        const target = this.blocksOf(container);
        if (drag.id) {
            const from = this.find(drag.id);
            const [block] = from.blocks.splice(from.index, 1);
            target.splice(from.container === container && from.index < index ? index - 1 : index, 0, block);
            this.select(block.id);
        } else {
            const block = this.make(drag.type);
            target.splice(index, 0, block);
            this.select(block.id);
        }
        this.changed();
    }

    // ------------------------------------------------------------
    // Text
    // ------------------------------------------------------------

    registerInline(blockId) {
        return (component, leaving) => {
            if (component) {
                (this.inlines ||= {})[blockId] = component;
            } else if (this.inlines?.[blockId] === leaving) {
                delete this.inlines[blockId];
            }
        };
    }

    get inlineOfSelected() {
        return this.inlines?.[this.state.selected];
    }

    format(command, value) {
        this.inlineOfSelected?.command(command, value);
    }

    insertTag(tag) {
        const text = `{{${tag}}}`;
        if (this.inlineOfSelected) {
            this.inlineOfSelected.command("insertText", text);
        } else if (this.selectedBlock && "label" in this.selectedBlock) {
            this.set(this.selectedBlock, "label", `${this.selectedBlock.label || ""}${text}`);
        }
    }

    applyLink(value) {
        value = value.trim();
        this.state.linkOpen = false;
        if (!value) {
            this.format("unlink");
        } else {
            this.format("createLink", /^([a-z]+:|\{\{|\/)/i.test(value) ? value : `https://${value}`);
        }
    }

    // ------------------------------------------------------------
    // Pictures, templates and preview
    // ------------------------------------------------------------

    async upload(ev, target, name) {
        const [file] = ev.target.files;
        ev.target.value = "";
        if (!file) {
            return;
        }
        this.state.uploading = true;
        try {
            const address = await this.orm.call("advanced.marketing.design", "upload_image", [file.name, await readFile(file)]);
            this.set(target, name, address);
        } finally {
            this.state.uploading = false;
        }
    }

    async openTemplates() {
        this.state.tab = "templates";
        if (!this.state.templates) {
            const templates = await this.orm.searchRead(
                "advanced.marketing.template", [], ["name", "category_id", "subject", "preview_text", "design"]);
            const previews = await Promise.all(templates.map((template) =>
                this.orm.call("advanced.marketing.design", "render_preview", [template.design || {}])));
            this.state.templates = templates.map((template, index) => ({ ...template, html: previews[index] }));
        }
    }

    useTemplate(template) {
        const design = clone(template.design || {});
        this.state.design.settings = { ...DEFAULT_SETTINGS, ...(design.settings || {}) };
        this.state.design.blocks = this.withIds(design.blocks || []);
        this.select(null);
        this.changed();
        const { record } = this.props;
        const changes = {};
        for (const name of ["subject", "preview_text"]) {
            if (name in record.data && !record.data[name] && template[name]) {
                changes[name] = template[name];
            }
        }
        record.update(changes);
        this.notification.add(_t("Template \"%s\" is in place. Undo brings back what you had.", template.name), { type: "success" });
    }

    async showPreview(mode) {
        this.state.mode = mode;
        if (mode !== "edit") {
            const design = clone(this.state.design);
            this.state.preview = await this.orm.call(
                "advanced.marketing.design", "render_preview", [design, this.props.record.data.preview_text || ""]);
        }
    }

    get pageStyle() {
        const { settings } = this.state.design;
        return `background-color:${settings.background};`;
    }

    get emailStyle() {
        const { settings } = this.state.design;
        const font = (FONTS[settings.font] || FONTS.modern)[1];
        return `max-width:${settings.width}px;background-color:${settings.content_background};color:${settings.text_color};` +
            `border-radius:${settings.radius}px;font-family:${font};--am-link:${settings.link_color};`;
    }
}

registry.category("fields").add("am_email_designer", {
    component: EmailDesigner,
    displayName: _t("Email Designer"),
    supportedTypes: ["json"],
});
