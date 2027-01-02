from lxml import etree

from odoo import api, fields, models


class EmEventLinkMixin(models.AbstractModel):
    """An Event on another app's records.

    The integration modules (``event_management_<app>``) add this mixin to the
    app's models. The field is placed in the form's Organisation section (or an
    Event section when the form has none), added as an optional list column and
    as a search field with an "Event" group-by, so the integration modules need
    no view of their own for it. Views that already have the field are left alone.
    """
    _name = 'em.event.link.mixin'
    _description = 'Event Link'

    em_event_id = fields.Many2one('em.event', string='Event', index='btree_not_null', ondelete='set null')

    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if arch.xpath("//field[@name='em_event_id'][not(ancestor::field)]"):
            return arch, view
        if view_type == 'form':
            self._em_add_form_field(arch)
        elif view_type == 'list' and arch.tag == 'list':
            arch.append(etree.Element('field', {'name': 'em_event_id', 'optional': 'hide'}))
        elif view_type == 'search' and arch.tag == 'search':
            self._em_add_search_field(arch)
        return arch, view

    @api.model
    def _em_add_form_field(self, arch):
        field = etree.Element('field', {
            'name': 'em_event_id',
            'options': "{'no_create': True}",
            'context': "{'em_event_pick': True}",
        })
        section = next(iter(arch.xpath("//group[@name='org_structure']")), None)
        if section is None:
            division = next(iter(arch.xpath("//field[@name='org_division_id'][not(ancestor::field)]")), None)
            section = division.getparent() if division is not None else None
        if section is not None:
            section.append(field)
            # The section hides itself when no level has units; it now also
            # holds the Event, so it always shows.
            if 'org_show' in (section.get('invisible') or ''):
                del section.attrib['invisible']
            return
        group = etree.Element('group', {'name': 'em_event', 'string': self.env._('Event')})
        group.append(field)
        container = next(iter(arch.xpath('./sheet')), arch)
        notebook = next(iter(container.xpath('./notebook')), None)
        if notebook is not None:
            notebook.addprevious(group)
        else:
            container.append(group)

    @api.model
    def _em_add_search_field(self, arch):
        arch.append(etree.Element('field', {'name': 'em_event_id'}))
        group_by = etree.Element('filter', {
            'name': 'groupby_em_event', 'string': self.env._('Event'), 'context': "{'group_by': 'em_event_id'}"})
        existing = next(iter(arch.xpath('./group')), None)
        if existing is not None:
            existing.append(group_by)
        else:
            arch.append(group_by)
