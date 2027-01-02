from lxml import etree

from odoo import api, fields, models

from odoo.addons.org_structure.models.org_scope_mixin import ORG_FIELD_NAMES, ORG_LEVELS


class BulkUpdateMixin(models.AbstractModel):
    # The Organisation fields, with their cascading levels. The dialog itself is
    # not scoped, nor filled in from the user's home units.
    _name = 'bulk.update.mixin'
    _inherit = ['bulk.update.mixin', 'org.scope.mixin']
    _org_scoped = False
    _org_form_section = False

    update_org_division_id = fields.Boolean('Change Division')
    update_org_business_unit_id = fields.Boolean('Change Business Unit')
    update_org_location_id = fields.Boolean('Change Location')
    update_org_department_id = fields.Boolean('Change Department')

    @api.model
    def _bulk_has_org(self):
        return 'org_division_id' in self.env[self._bulk_model]._fields

    @api.model
    def _bulk_form_sections(self, container):
        super()._bulk_form_sections(container)
        if not self._bulk_has_org():
            return
        # Named org_structure: disabled levels are hidden and labels replaced there.
        section = etree.SubElement(container, 'group', {
            'name': 'org_structure',
            'string': self.env._('Organisation'),
            'invisible': ' and '.join(f'not org_show_{level}' for level in ORG_LEVELS),
        })
        for level in ORG_LEVELS:
            etree.SubElement(section, 'field', {'name': f'org_show_{level}', 'invisible': '1'})
        for level in ORG_LEVELS:
            first = len(section)
            self._bulk_add_field(section, f'org_{level}_id')
            for node in section[first:]:
                node.set('invisible', f'not org_show_{level}')
                node.set('class', f"{node.get('class') or ''} o_org_level_{level}".strip())

    def _bulk_changed_names(self):
        names = super()._bulk_changed_names()
        if self._bulk_has_org():
            names += [name for name in ORG_FIELD_NAMES if self[f'update_{name}']]
        return names

    def _bulk_values(self):
        # Written per record below, as the levels depend on each other.
        return {name: value for name, value in super()._bulk_values().items() if name not in ORG_FIELD_NAMES}

    def _bulk_write(self, records, vals):
        super()._bulk_write(records, vals)
        if not self._bulk_has_org():
            return
        ticked = [level for level in ORG_LEVELS if self[f'update_org_{level}_id']]
        if not ticked:
            return
        given = [level for level in ticked if self[f'org_{level}_id']]
        # The lowest unit picked decides the levels above it.
        upper = ORG_LEVELS[:ORG_LEVELS.index(given[-1]) + 1] if given else ()
        org_vals = {f'org_{level}_id': self[f'org_{level}_id'].id for level in upper}
        org_vals.update({f'org_{level}_id': False for level in ticked if level not in upper})
        for record in records:
            record_vals = dict(org_vals)
            # Other units stay, unless they belong to another unit than the new ones.
            for lower in ORG_LEVELS[len(upper):]:
                name = f'org_{lower}_id'
                unit = record[name]
                if name in record_vals or not unit:
                    continue
                for level in ORG_LEVELS[:ORG_LEVELS.index(lower)]:
                    if f'org_{level}_id' in org_vals:
                        ancestor = unit[f'{level}_id']
                        if ancestor and ancestor.id != org_vals[f'org_{level}_id']:
                            record_vals[name] = False
                            break
            record.write(record_vals)
