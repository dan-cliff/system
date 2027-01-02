def migrate(cr, version):
    # User / recipient fields became paths, so they can also be on a linked
    # record: carry over the single fields chosen so far.
    for table, old, path in (
        ('wf_step', 'activity_user_field_id', 'activity_user_field_path'),
        ('wf_step', 'notification_user_field_id', 'notification_user_field_path'),
        ('wf_step', 'email_to_field_id', 'email_to_field_path'),
        ('wf_step_field_mapping', 'value_user_field_id', 'value_user_field_path'),
    ):
        cr.execute(f"""
            UPDATE {table} t
               SET {path} = f.name
              FROM ir_model_fields f
             WHERE f.id = t.{old} AND t.{path} IS NULL
        """)
