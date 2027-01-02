from lxml import etree

from odoo import api, models

from .org_scope_mixin import ORG_FIELD_NAMES, ORG_LEVEL_MODELS, ORG_LEVELS

ORG_UNIT_MODELS = set(ORG_LEVEL_MODELS.values())
# Models whose views and fields are all about the organisation structure.
ORG_VIEW_MODELS = ORG_UNIT_MODELS | {'res.users.org.scope', 'org.chart.wizard'}
# Fields of res.users / res.config.settings named after the levels.
ORG_FIELD_PREFIXES = ('org_', 'home_')


def _org_node_level(node):
    """The level a view node is about, from its field name, its label's
    target, its name or an ``o_org_level_<level>`` class; else None."""
    name = node.get('name') or node.get('for') or ''
    for level in ORG_LEVELS:
        if name in (f'org_{level}_id', f'home_{level}_id', f'org_scope_{level}',
                    f'effective_{level}_ids', f'{level}_ids', f'{level}_id',
                    f'{level}_count'):
            return level
        if f'o_org_level_{level}' in (node.get('class') or '').split():
            return level
    return None


class Base(models.AbstractModel):
    _inherit = 'base'

    def _org_is_scoped(self):
        return bool(getattr(type(self), '_org_scoped', False)) and 'org_division_id' in self._fields

    def _org_parent_field_name(self):
        """The Many2one to the parent record whose Organisation a new record
        copies, or False. ``_org_parent_field`` on the model wins; otherwise
        a Many2one to another Organisation-aware model that is either
        required or the inverse of that model's One2many (e.g. a Task's
        Project), required ones first."""
        cache = getattr(self.pool, '_org_parent_fields', None)
        if cache is None:
            cache = self.pool._org_parent_fields = {}
        if self._name not in cache:
            name = getattr(type(self), '_org_parent_field', None)
            if name is None:
                candidates = [
                    field for field in self._fields.values()
                    if field.type == 'many2one' and field.store
                    and field.comodel_name != self._name
                    and field.name not in ORG_FIELD_NAMES
                    and self.env[field.comodel_name]._org_is_scoped()
                ]
                required = [field for field in candidates if field.required]
                inverse = [
                    field for field in candidates
                    if any(
                        other.type == 'one2many' and other.comodel_name == self._name
                        and other.inverse_name == field.name
                        for other in self.env[field.comodel_name]._fields.values()
                    )
                ]
                name = (required or inverse or [None])[0]
                name = name.name if name else False
            cache[self._name] = name
        return cache[self._name]

    def _org_values_from_parent(self, parent_id):
        """The parent's four Organisation values (all False when it has none,
        so the child stays unassigned like its parent)."""
        parent_field = self._org_parent_field_name()
        parent = self.env[self._fields[parent_field].comodel_name].sudo().browse(parent_id).exists()
        if not parent:
            return {}
        return {name: parent[name].id for name in ORG_FIELD_NAMES}

    def _org_values_from_user(self):
        """The logged-in user's Home Division / Business Unit / Location /
        Department, or nothing when no home is set."""
        user = self.env.user
        if not any(user[f'home_{level}_id'] for level in ORG_LEVELS):
            return {}
        return {f'org_{level}_id': user[f'home_{level}_id'].id for level in ORG_LEVELS}

    # New records take their Organisation from the parent they are created
    # from (e.g. a Feed for an Enclosure); otherwise from the logged-in
    # user's home units. Values given explicitly always win.
    @api.model
    def default_get(self, fields):
        res = super().default_get(fields)
        if not self._org_is_scoped() or any(res.get(name) for name in ORG_FIELD_NAMES):
            return res
        parent_field = self._org_parent_field_name()
        parent_id = parent_field and res.get(parent_field)
        values = self._org_values_from_parent(parent_id) if parent_id else self._org_values_from_user()
        res.update({name: value for name, value in values.items() if name in fields})
        return res

    @api.model_create_multi
    def create(self, vals_list):
        if self._org_is_scoped():
            parent_field = self._org_parent_field_name()
            for vals in vals_list:
                if any(vals.get(name) for name in ORG_FIELD_NAMES):
                    self._org_complete_values(vals)
                elif parent_field and vals.get(parent_field):
                    # Explicit (possibly empty) values, so the user's home
                    # units don't override the parent's through default_get.
                    vals.update(self._org_values_from_parent(vals[parent_field]))
        return super().create(vals_list)

    def _org_complete_values(self, vals):
        """Fill the levels missing from ``vals`` from the units given: levels
        above the lowest given unit come from it, levels below stay empty.
        This keeps default_get (the user's home units) from mixing in."""
        units = {
            level: self.env[model].browse(vals[f'org_{level}_id'])
            for level, model in ORG_LEVEL_MODELS.items() if vals.get(f'org_{level}_id')
        }
        lowest = [level for level in ORG_LEVELS if level in units][-1]
        unit = units[lowest]
        # org units store all their parents, e.g. a department's division_id
        above = ORG_LEVELS[:ORG_LEVELS.index(lowest)]
        for level in ORG_LEVELS:
            name = f'org_{level}_id'
            if name not in vals:
                vals[name] = unit[f'{level}_id'].id if level in above else False

    # Forms of Organisation-aware models get an Organisation section, shown
    # only for the levels that have units. Every view then follows Settings ›
    # Organisational Management: disabled levels are hidden and the levels'
    # labels replace the default names.
    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if (view_type == 'form' and 'org_division_id' in self._fields
                and 'org_show_division' in self._fields
                and getattr(type(self), '_org_form_section', True)
                and not arch.xpath("//field[@name='org_division_id']")):
            self._org_add_form_section(arch)
        if (view_type == 'search' and arch.tag == 'search'
                and 'org_division_id' in self._fields
                and getattr(type(self), '_org_search', False)):
            self._org_add_search_options(arch)
        self._org_adapt_arch(arch)
        return arch, view

    @api.model
    def _org_adapt_arch(self, arch):
        config = self.env['org.config']
        disabled = {level for level in ORG_LEVELS if not config._is_enabled(level)}
        # Anywhere: the Organisation fields of disabled levels.
        for level in disabled:
            for node in arch.xpath(f"//field[@name='org_{level}_id']"):
                self._org_hide_node(node)
        # Organisation-specific parts: hide every disabled-level node, relabel.
        if self._name in ORG_VIEW_MODELS:
            parts = [arch]
        else:
            parts = arch.xpath(
                "//group[@name='org_structure'] | //page[@name='org_structure']"
                " | //block[@name='org_structure_settings']")
        for part in parts:
            hide = part.tag != 'block'  # the Settings block shows every level
            for node in part.iter(etree.Element):
                if hide and _org_node_level(node) in disabled:
                    self._org_hide_node(node)
                for attr in ('string', 'help', 'placeholder', 'title', 'confirm'):
                    if node.get(attr):
                        node.set(attr, config._relabel(node.get(attr)))
                if node.text:
                    node.text = config._relabel(node.text)
                if node.tail:
                    node.tail = config._relabel(node.tail)

    @api.model
    def _org_hide_node(self, node):
        parent = node.getparent()
        if node.tag == 'field' and parent is not None and parent.tag == 'list':
            node.set('column_invisible', '1')
        elif parent is not None and parent.tag == 'button':
            parent.set('invisible', '1')
        else:
            node.set('invisible', '1')

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        res = super().fields_get(allfields, attributes)
        config = self.env['org.config']
        if not config._relabel_rules():
            return res
        whole_model = self._name in ORG_VIEW_MODELS
        prefixed = self._name in ('res.users', 'res.config.settings')
        for name, description in res.items():
            if not (whole_model or name in ORG_FIELD_NAMES
                    or (prefixed and name.startswith(ORG_FIELD_PREFIXES))
                    or description.get('relation') in ORG_UNIT_MODELS):
                continue
            for key in ('string', 'help'):
                if description.get(key):
                    description[key] = config._relabel(description[key])
            if description.get('selection') and isinstance(description['selection'], list):
                description['selection'] = [
                    (value, config._relabel(label)) for value, label in description['selection']
                ]
        return res

    @api.model
    def _org_add_search_options(self, arch):
        """A search field and a group-by for each enabled level the view
        doesn't have yet. Only for models with ``_org_search = True``."""
        config = self.env['org.config']
        groups = next(iter(arch.xpath('./group')), None)
        for level in ORG_LEVELS:
            name = f'org_{level}_id'
            if not config._is_enabled(level) or arch.xpath(f"//field[@name='{name}']"):
                continue
            field = etree.Element('field', {'name': name})
            if groups is None:
                groups = etree.SubElement(arch, 'group')
            groups.addprevious(field)
            etree.SubElement(groups, 'filter', {
                'name': f'group_{name}',
                'string': config._label(level),
                'context': f"{{'group_by': '{name}'}}",
            })

    @api.model
    def _org_add_form_section(self, arch):
        group = etree.Element('group', {
            'name': 'org_structure',
            'string': self.env._('Organisation'),
            'invisible': ' and '.join(f'not org_show_{level}' for level in ORG_LEVELS),
        })
        for level in ORG_LEVELS:
            etree.SubElement(group, 'field', {'name': f'org_show_{level}', 'invisible': '1'})
        for level in ORG_LEVELS:
            etree.SubElement(group, 'field', {
                'name': f'org_{level}_id',
                'invisible': f'not org_show_{level}',
                'options': "{'no_create': True}",
            })
        # Models with _org_form_company = True show their Company field at the
        # top of the section (multi-company users then always see the section).
        if getattr(type(self), '_org_form_company', False):
            company = next(iter(arch.xpath(
                "//field[@name='company_id'][not(ancestor::field)][not(ancestor::list)]")), None)
            if company is not None:
                company.getparent().remove(company)
                company.tail = None
                group.insert(0, company)
                if self.env.user.has_group('base.group_multi_company'):
                    del group.attrib['invisible']
        container = next(iter(arch.xpath('./sheet')), arch)
        notebook = next(iter(container.xpath('./notebook')), None)
        if notebook is not None:
            notebook.addprevious(group)
        else:
            container.append(group)
