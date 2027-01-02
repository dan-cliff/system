import { _t } from "@web/core/l10n/translation";

// The blocks of the email designer. models/design.py turns the same blocks into
// the email that is sent: a new type or setting goes in both files.

const align = { name: "align", label: _t("Align"), control: "align" };
const padding = { name: "padding", label: _t("Space Around"), control: "range", min: 0, max: 80, default: 16 };
const background = { name: "background_color", label: _t("Background"), control: "color", clearable: true };
const color = { name: "color", label: _t("Colour"), control: "color", default: "#333A56" };
const url = { name: "url", label: _t("Link"), control: "text", placeholder: "https://" };

export const NETWORKS = {
    facebook: ["Facebook", "#0A6CF0"],
    instagram: ["Instagram", "#FF5A6E"],
    x: ["X", "#2A3F8F"],
    linkedin: ["LinkedIn", "#0A6CF0"],
    youtube: ["YouTube", "#FF5A6E"],
    tiktok: ["TikTok", "#2A3F8F"],
    website: [_t("Website"), "#14A3A3"],
};

export const FONTS = {
    modern: [_t("Modern"), "'Segoe UI', Roboto, Helvetica, Arial, sans-serif"],
    sans: ["Arial", "Arial, Helvetica, sans-serif"],
    serif: ["Georgia", "Georgia, 'Times New Roman', serif"],
    mono: ["Courier", "'Courier New', Courier, monospace"],
};

export const DEFAULT_SETTINGS = {
    background: "#F2F2FA", content_background: "#FFFFFF", text_color: "#333A56", link_color: "#0A6CF0",
    font: "modern", width: 600, radius: 12,
};

export const STYLE_FIELDS = [
    { name: "background", label: _t("Page Background"), control: "color" },
    { name: "content_background", label: _t("Email Background"), control: "color" },
    { name: "text_color", label: _t("Text"), control: "color" },
    { name: "link_color", label: _t("Links"), control: "color" },
    { name: "font", label: _t("Font"), control: "select", options: Object.entries(FONTS).map(([v, [l]]) => [v, l]) },
    { name: "width", label: _t("Width"), control: "range", min: 320, max: 900, step: 10 },
    { name: "radius", label: _t("Rounded Corners"), control: "range", min: 0, max: 40 },
];

export const BLOCKS = {
    heading: {
        label: _t("Heading"), icon: "fa-header",
        defaults: { text: _t("Heading"), align: "left", size: 26, color: "#2A3F8F", padding: 16 },
        fields: [align, { name: "size", label: _t("Size"), control: "range", min: 14, max: 60 }, color, background, padding],
    },
    text: {
        label: _t("Text"), icon: "fa-align-left",
        // a getter: translations aren't loaded yet when this file is
        defaults: { get html() { return `<p>${_t("Write your text here.")}</p>`; }, align: "left", padding: 12 },
        fields: [align, { name: "size", label: _t("Size"), control: "range", min: 10, max: 32, default: 16 }, color, background, padding],
    },
    image: {
        label: _t("Image"), icon: "fa-picture-o",
        defaults: { src: "", alt: "", url: "", align: "center", width: 100, radius: 0, padding: 12 },
        fields: [
            { name: "src", label: _t("Picture"), control: "image" },
            { name: "alt", label: _t("Description (for people who can't see it)"), control: "text" },
            url, align,
            { name: "width", label: _t("Width (%)"), control: "range", min: 10, max: 100 },
            { name: "radius", label: _t("Rounded Corners"), control: "range", min: 0, max: 60 },
            background, padding,
        ],
    },
    button: {
        label: _t("Button"), icon: "fa-hand-pointer-o",
        defaults: { label: _t("Find out more"), url: "", align: "left", background: "#0A6CF0", color: "#FFFFFF", radius: 8, padding: 16 },
        fields: [
            { name: "label", label: _t("Text"), control: "text" }, url, align,
            { name: "background", label: _t("Button Colour"), control: "color" },
            { name: "color", label: _t("Text Colour"), control: "color" },
            { name: "radius", label: _t("Rounded Corners"), control: "range", min: 0, max: 40 },
            background, padding,
        ],
    },
    columns: {
        label: _t("Columns"), icon: "fa-columns",
        defaults: { padding: 8, columns: [{ blocks: [] }, { blocks: [] }] },
        fields: [{ name: "columns", label: _t("Number of Columns"), control: "columns" }, background, padding],
    },
    divider: {
        label: _t("Divider"), icon: "fa-minus",
        defaults: { color: "#D9DBEE", padding: 12 },
        fields: [{ ...color, default: "#D9DBEE" }, background, padding],
    },
    spacer: {
        label: _t("Space"), icon: "fa-arrows-v",
        defaults: { height: 24, padding: 0 },
        fields: [{ name: "height", label: _t("Height"), control: "range", min: 4, max: 120 }, background],
    },
    video: {
        label: _t("Video"), icon: "fa-play-circle-o",
        defaults: { src: "", label: _t("Watch the video"), url: "", align: "center", padding: 12 },
        fields: [{ name: "src", label: _t("Picture"), control: "image" }, { name: "label", label: _t("Text"), control: "text" },
            { ...url, label: _t("Address of the Video") }, align, background, padding],
    },
    social: {
        label: _t("Social Links"), icon: "fa-share-alt",
        defaults: { align: "center", padding: 12, links: [{ network: "facebook", url: "" }, { network: "instagram", url: "" }] },
        fields: [{ name: "links", label: _t("Links"), control: "links" }, align, background, padding],
    },
    card: {
        label: _t("Marketing Card"), icon: "fa-id-card-o",
        defaults: { label: _t("Share your card"), align: "center", padding: 16 },
        fields: [{ name: "label", label: _t("Text"), control: "text" }, align, background, padding],
        help: _t("Shows each recipient's own card. Choose the card on the Settings tab of the mailing."),
    },
    html: {
        label: _t("HTML"), icon: "fa-code",
        defaults: { html: "<p>HTML</p>", padding: 12 },
        fields: [{ name: "html", label: _t("HTML Code"), control: "code" }, background, padding],
    },
    footer: {
        label: _t("Footer"), icon: "fa-window-minimize",
        defaults: { text: "", align: "center", padding: 24 },
        fields: [{ name: "text", label: _t("Extra Text"), control: "textarea" }, align, { ...color, default: "#6B6FA8" }, background, padding],
        help: _t("The company's name and address and the unsubscribe link are always shown."),
    },
};

export const MERGE_TAGS = [
    ["first_name|there", _t("First Name")],
    ["name", _t("Full Name")],
    ["email", _t("Email")],
    ["phone", _t("Mobile")],
    ["company", _t("Our Company")],
];
