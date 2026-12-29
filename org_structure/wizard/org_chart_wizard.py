import base64

from odoo import fields, models
from odoo.exceptions import UserError
from odoo.tools.misc import format_date

from ..models.org_scope_mixin import ORG_LEVEL_MODELS, ORG_LEVELS
from ..tools.org_chart import ChartNode, render_org_chart

LEVELS = ('company',) + ORG_LEVELS


class OrgChartWizard(models.TransientModel):
    _name = 'org.chart.wizard'
    _description = 'Generate Org Chart'

    company_ids = fields.Many2many('res.company', string='Companies')
    division_ids = fields.Many2many('org.division', string='Divisions')
    business_unit_ids = fields.Many2many('org.business.unit', string='Business Units')
    location_ids = fields.Many2many('org.location', string='Locations')
    department_ids = fields.Many2many('org.department', string='Departments')

    # Fixed choices the drawing code depends on, so plain selections.
    page_size = fields.Selection(
        [('a5', 'A5'), ('a4', 'A4'), ('a3', 'A3'), ('a2', 'A2'), ('a1', 'A1'), ('a0', 'A0'),
         ('slide', 'PowerPoint Slide')],
        string='Size', required=True, default='a4')
    file_format = fields.Selection(
        [('pdf', 'PDF'), ('png', 'PNG'), ('jpg', 'JPG')],
        string='Format', required=True, default='pdf')

    show_name = fields.Boolean(string='Name', default=True)
    show_code = fields.Boolean(string='Code')
    show_manager = fields.Boolean(string='Manager Name', default=True)
    show_parent = fields.Boolean(string='Parent')

    file_data = fields.Binary(string='File', attachment=False, readonly=True)
    file_name = fields.Char(readonly=True)

    def _get_tree(self):
        """Every unit the user may see: ``{(level, id): record}`` in display
        order and ``{key: parent key or None}``."""
        config = self.env['org.config']
        companies = self.env['res.company'].search([('id', 'in', self.env.user.company_ids.ids)])
        records = {('company', company.id): company for company in companies}
        parents = {}
        for company in companies:
            parent = company.sudo().parent_id
            while parent and ('company', parent.id) not in records:
                parent = parent.parent_id
            parents['company', company.id] = ('company', parent.id) if parent else None
        for level in ORG_LEVELS:
            if not config._is_enabled(level):
                continue
            # The configured parent level, then the enabled ones above it.
            parent_level = config._parent_level(level)
            above = ORG_LEVELS[:ORG_LEVELS.index(parent_level) + 1] if parent_level else ()
            for unit in self.env[ORG_LEVEL_MODELS[level]].search([]):
                keys = [(name, unit[f'{name}_id'].id) for name in reversed(above)]
                keys.append(('company', unit.company_id.id))
                parent = next((key for key in keys if key in records), None)
                if parent:  # else in a company the user can't see
                    records[level, unit.id] = unit
                    parents[level, unit.id] = parent
        return records, parents

    def _filter_tree(self, records, parents):
        """Keys to draw. Each level with a selection only keeps the selected
        units and what is under them; the units above are kept to show where
        they belong. Empty levels don't filter."""
        config = self.env['org.config']
        selected = {
            level: {(level, record_id) for record_id in self[f'{level}_ids'].ids}
            for level in LEVELS
            if self[f'{level}_ids'] and (level == 'company' or config._is_enabled(level))
        }

        def path(key):
            """The unit and those above it, one per level (so up to its own
            company, not that company's parents)."""
            keys = {}
            while key and key[0] not in keys:
                keys[key[0]] = key
                key = parents[key]
            return keys

        kept = set()
        for key in records:
            level = key[0]
            keys = path(key)
            index = LEVELS.index(level)
            above = [name for name in selected if LEVELS.index(name) <= index]
            if any(keys.get(name) not in selected[name] for name in above):
                continue
            # A filter lower down decides which units show; one that isn't
            # selected itself then only shows above those.
            if level not in selected and len(above) < len(selected):
                continue
            kept.update(keys.values())
            if 'company' not in selected:
                parent = parents[keys['company']]
                while parent:
                    kept.add(parent)
                    parent = parents[parent]

        missing = [key for keys in selected.values() for key in keys if key not in kept]
        if missing:
            raise UserError(self.env._(
                "Nothing to show for %(units)s: not under the other Companies or units selected. "
                "Remove it, or also select what it belongs to.",
                units=', '.join(
                    (records[key] if key in records
                     else self.env[ORG_LEVEL_MODELS.get(key[0], 'res.company')].sudo().browse(key[1])
                     ).display_name for key in missing),
            ))
        return kept

    def _node(self, level, record, parent):
        """The box of a unit with the ticked details (empty ones left out)."""
        record = record.sudo()
        meta = []
        if self.show_code and 'code' in record._fields and record.code:
            meta.append(self.env._("Code: %s", record.code))
        if self.show_manager and 'manager_id' in record._fields and record.manager_id:
            meta.append(self.env._("Manager: %s", record.manager_id.name))
        if self.show_parent:
            if level == 'company':
                parent = record.parent_id
            if parent:
                meta.append(self.env._("Parent: %s", parent.sudo().name))
        return ChartNode(level, record.name if self.show_name else '', meta)

    def _get_chart_roots(self):
        self.ensure_one()
        # All the user's companies, not only those ticked in the switcher.
        self = self.with_context(org_all_companies=True)
        records, parents = self._get_tree()
        kept = self._filter_tree(records, parents)
        nodes = {
            key: self._node(key[0], record, records.get(parents[key]))
            for key, record in records.items() if key in kept
        }
        roots = []
        for key, node in nodes.items():
            parent = parents[key]
            while parent and parent not in nodes:
                parent = parents[parent]
            (nodes[parent].children if parent else roots).append(node)
        return roots

    def action_generate(self):
        self.ensure_one()
        if not (self.show_name or self.show_code or self.show_manager or self.show_parent):
            raise UserError(self.env._("Select at least one detail to include in the org chart."))
        roots = self._get_chart_roots()
        if not roots:
            raise UserError(self.env._("There are no companies or organisation units to show."))
        config = self.env['org.config']
        labels = {'company': self.env._("Company")}
        labels.update({level: config._label(level) for level in ORG_LEVELS})
        title = self.env._("Organisation Chart")
        data = render_org_chart(
            roots, self.page_size, self.file_format, title,
            format_date(self.env, fields.Date.context_today(self), date_format='dd/MM/yyyy'),
            labels)
        size = dict(self._fields['page_size'].selection)[self.page_size]
        self.write({
            'file_data': base64.b64encode(data),
            'file_name': f'{title} - {size}.{self.file_format}',
        })
        return {
            'type': 'ir.actions.client',
            'tag': 'org_structure.download_org_chart',
            'params': {'wizard_id': self.id},
        }
