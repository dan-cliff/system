def migrate(cr, version):
    """The Workflow Engine integration (contractor_management_workflow) is gone.
    Where it was switched on, mark it to be uninstalled at the end of this
    update, which removes its field, view and data."""
    cr.execute("""
        UPDATE ir_module_module
           SET state = 'to remove'
         WHERE name = 'contractor_management_workflow'
           AND state IN ('installed', 'to upgrade')
    """)
