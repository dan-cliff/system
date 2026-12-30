"""Works out what belongs to a set of companies, and deletes it.

Everything is driven by the database's foreign keys (pg_constraint) and the
ORM registry, never by a list of models, so any installed app is covered.

A record is *owned* when its ``company_id`` is one of the companies, or its
``company_ids`` holds only those companies. The *doomed* set is the owned
records plus everything that cascades from them (lines, messages,
attachments, ...). A record is a *survivor* when it, or the record it is a
line of, belongs to another company: survivors are never archived or deleted.

When a record that stays can't do without a doomed one:

* the doomed record is kept (archived and without a company) if its model
  allows that, e.g. contacts and products, and the record that needs it is a
  survivor or a shared record in its own right (one that can be archived);
* otherwise, a survivor makes the deletion impossible (a *conflict*);
* otherwise, the record belongs to no company, and is deleted too.
"""
from collections import defaultdict

from odoo.tools import SQL

# Records of these are never owned by, nor deleted with, a company. An
# attachment's company is only where it was uploaded: it follows its record.
NOT_OWNED = {'res_company', 'res_users', 'ir_attachment'}
# Shared system tables: always stay, whatever they refer to.
SYSTEM_TABLES = {
    'res_users', 'res_groups', 'res_groups_privilege', 'res_lang', 'res_currency', 'res_country',
    'res_country_state', 'ir_model', 'ir_model_fields', 'ir_module_module', 'ir_module_category',
    'ir_ui_menu', 'ir_actions', 'ir_act_window', 'ir_act_server', 'ir_act_client',
    'ir_act_report_xml', 'ir_act_url', 'ir_cron', 'ir_rule', 'ir_model_access',
}
# Records tied to another by model name + id: (table, model column, id column).
POLYMORPHIC = [
    ('ir_attachment', 'res_model', 'res_id'),
    ('mail_message', 'model', 'res_id'),
    ('mail_followers', 'res_model', 'res_id'),
    ('mail_activity', 'res_model', 'res_id'),
    ('rating_rating', 'res_model', 'res_id'),
    ('ir_model_data', 'model', 'res_id'),
]
DOOMED = 'company_removal_doomed'
KEPT = 'company_removal_kept'
EXTRA = 'company_removal_extra'
MODELS = 'company_removal_models'
MAX_ROUNDS = 100
PARENT_DEPTH = 3


class Edge:
    """A foreign key: ``table.column`` refers to ``target``."""
    __slots__ = ('table', 'column', 'target', 'action', 'required')

    def __init__(self, table, column, target, action, required):
        self.table = table
        self.column = column
        self.target = target
        self.action = action  # c: cascade, n: set null, r / a: restrict
        self.required = required


class CompanyRemovalPlanner:

    def __init__(self, env, companies):
        self.env = env(su=True)
        self.cr = env.cr
        self.company_ids = tuple(companies.ids)
        self.conflicts = []  # (edge, [(record id, target id), ...])
        self.env.flush_all()
        self._load_schema()
        self._create_tables()

    # ------------------------------------------------------------------
    # Schema
    # ------------------------------------------------------------------
    def _load_schema(self):
        self.models = defaultdict(list)  # table: [model, ...]
        for model in self.env.registry.values():
            if model._auto and not model._abstract:
                self.models[model._table].append(self.env[model._name])

        self.cr.execute("""
            SELECT c.relname, a.attname, a.attnotnull
              FROM pg_class c
              JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
             WHERE c.relnamespace = current_schema::regnamespace AND c.relkind IN ('r', 'p')
        """)
        self.columns = defaultdict(dict)
        for table, column, notnull in self.cr.fetchall():
            self.columns[table][column] = notnull
        self.tables = self._non_empty(self.columns)

        self.cr.execute("""
            SELECT c.relname, a.attname, t.relname, k.confdeltype
              FROM pg_constraint k
              JOIN pg_class c ON c.oid = k.conrelid
              JOIN pg_class t ON t.oid = k.confrelid
              JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = k.conkey[1]
             WHERE k.contype = 'f' AND cardinality(k.conkey) = 1
               AND c.relnamespace = current_schema::regnamespace
        """)
        self.edges_to = defaultdict(list)
        self.edges_from = defaultdict(list)
        for table, column, target, action in self.cr.fetchall():
            if table not in self.tables or target not in self.tables:
                continue
            required = self.columns[table][column] or any(
                model._fields[column].required for model in self.models[table] if column in model._fields)
            edge = Edge(table, column, target, action, required)
            self.edges_to[target].append(edge)
            self.edges_from[table].append(edge)

        # How each table says which company its records belong to.
        self.owner_column = set()
        self.owner_relation = {}  # table: (relation, column1, column2)
        for table, models in self.models.items():
            if table in NOT_OWNED or table not in self.tables:
                continue
            for model in models:
                field = model._fields.get('company_id')
                if (field and field.type == 'many2one' and field.comodel_name == 'res.company'
                        and 'company_id' in self.columns[table]):
                    self.owner_column.add(table)
                field = model._fields.get('company_ids')
                if (field and field.type == 'many2many' and field.comodel_name == 'res.company'
                        and field.store and field.relation in self.columns):
                    self.owner_relation[table] = (field.relation, field.column1, field.column2)

    def _non_empty(self, tables):
        """The tables that may hold records. Looks at their size on disk, not
        inside them: a query on every table would hold a lock on each of them
        and on all their indexes, more than PostgreSQL allows by default."""
        self.cr.execute("""
            SELECT relname FROM pg_class
             WHERE relnamespace = current_schema::regnamespace AND relname = ANY(%s)
               AND pg_relation_size(oid) > 0
        """, [sorted(tables)])
        return {row[0] for row in self.cr.fetchall()}

    def _create_tables(self):
        for name in (DOOMED, KEPT, EXTRA):
            self.cr.execute(SQL("DROP TABLE IF EXISTS pg_temp.%s", SQL.identifier(name)))
            self.cr.execute(SQL(
                "CREATE TEMP TABLE %s (tbl varchar, id integer, gen integer, PRIMARY KEY (tbl, id)) ON COMMIT DROP",
                SQL.identifier(name)))
        self.cr.execute(SQL("DROP TABLE IF EXISTS pg_temp.%s", SQL.identifier(MODELS)))
        self.cr.execute(SQL(
            "CREATE TEMP TABLE %s (tbl varchar, model varchar) ON COMMIT DROP", SQL.identifier(MODELS)))
        self.cr.execute_values(
            f"INSERT INTO {MODELS} (tbl, model) VALUES %s",
            [(table, model._name) for table, models in self.models.items() for model in models])

    def _model(self, table):
        """The model a table's records are shown as."""
        models = self.models.get(table)
        if not models:
            return None
        return next((model for model in models if model._name.replace('.', '_') == table), models[0])

    def _can_keep(self, table):
        """Whether a record of this table can stay without a company: it can be
        archived, and its company is optional (or is its parent's)."""
        model = self._model(table)
        if model is None or not self._active_column(table):
            return False
        if table in self.owner_column:
            return not self.columns[table]['company_id'] and not model._fields['company_id'].required
        if table in self.owner_relation:
            return False
        return any(self._can_keep(self.env[parent]._table) for parent in model._inherits)

    def _active_column(self, table):
        model = self._model(table)
        name = model is not None and not model._transient and model._active_name
        return name if name and name in self.columns[table] else None

    # ------------------------------------------------------------------
    # Conditions
    # ------------------------------------------------------------------
    def _is_in(self, name, table, alias):
        return SQL("EXISTS (SELECT 1 FROM %s x WHERE x.tbl = %s AND x.id = %s)",
                   SQL.identifier(name), table, SQL.identifier(alias, 'id'))

    def _survives(self, table, alias, depth=0):
        """Condition: the record has to stay (another company's, or kept)."""
        if table in SYSTEM_TABLES:
            return SQL("TRUE")
        if table == 'res_company':
            return SQL("%s NOT IN %s", SQL.identifier(alias, 'id'), self.company_ids)
        parts = []
        if 'id' in self.columns[table]:
            parts.append(self._is_in(KEPT, table, alias))
        # Without a company of its own, a record is its parent's.
        parents = SQL("FALSE")
        if depth < PARENT_DEPTH:
            conditions = []
            for index, edge in enumerate(self.edges_from[table]):
                if edge.action != 'c' or edge.target in SYSTEM_TABLES or edge.target in ('res_company', table):
                    continue
                if not (edge.target in self.owner_column or edge.target in self.owner_relation
                        or edge.required):
                    continue
                parent = f'p{depth}_{index}'
                conditions.append(SQL(
                    "EXISTS (SELECT 1 FROM %s %s WHERE %s = %s AND %s)",
                    SQL.identifier(edge.target), SQL.identifier(parent),
                    SQL.identifier(parent, 'id'), SQL.identifier(alias, edge.column),
                    self._survives(edge.target, parent, depth + 1)))
            if conditions:
                parents = SQL("(%s)", SQL(" OR ").join(conditions))
        if table in self.owner_column:
            company = SQL.identifier(alias, 'company_id')
            parts.append(SQL("(%s IS NOT NULL AND %s NOT IN %s)", company, company, self.company_ids))
            parts.append(SQL("(%s IS NULL AND %s)", company, parents))
        elif table in self.owner_relation:
            relation, column1, column2 = self.owner_relation[table]
            parts.append(SQL(
                "EXISTS (SELECT 1 FROM %s r WHERE r.%s = %s AND r.%s NOT IN %s)",
                SQL.identifier(relation), SQL.identifier(column1), SQL.identifier(alias, 'id'),
                SQL.identifier(column2), self.company_ids))
        else:
            parts.append(parents)
        return SQL("(%s)", SQL(" OR ").join(parts))

    # ------------------------------------------------------------------
    # Planning
    # ------------------------------------------------------------------
    def plan(self, delete):
        """Fill the doomed (and, when deleting, kept) tables."""
        for _round in range(MAX_ROUNDS):
            self._close()
            if not delete or not self._settle():
                return self
        raise RuntimeError("Company removal: the plan does not settle")

    def _insert(self, table, gen, query):
        self.cr.execute(SQL(
            "INSERT INTO %s (tbl, id, gen) SELECT DISTINCT %s, q.id, %s FROM (%s) q ON CONFLICT DO NOTHING",
            SQL.identifier(DOOMED), table, gen, query))
        return self.cr.rowcount

    def _close(self):
        """The owned records and everything that cascades from them."""
        self.cr.execute(SQL("TRUNCATE %s", SQL.identifier(DOOMED)))
        found = {'res_company'}
        self._insert('res_company', 0, SQL("SELECT id FROM res_company WHERE id IN %s", self.company_ids))
        if self._insert('res_partner', 0, SQL(
                "SELECT a.id FROM res_partner a JOIN res_company c ON c.partner_id = a.id"
                " WHERE c.id IN %s AND NOT %s",
                self.company_ids, self._survives('res_partner', 'a'))):
            found.add('res_partner')
        for table in self.owner_column:
            if self._insert(table, 0, SQL(
                    "SELECT a.id FROM %s a WHERE a.company_id IN %s AND NOT %s",
                    SQL.identifier(table), self.company_ids, self._is_in(KEPT, table, 'a'))):
                found.add(table)
        for table, (relation, column1, column2) in self.owner_relation.items():
            if table in self.owner_column:
                continue
            if self._insert(table, 0, SQL(
                    "SELECT a.id FROM %s a JOIN %s r ON r.%s = a.id WHERE r.%s IN %s AND NOT %s",
                    SQL.identifier(table), SQL.identifier(relation), SQL.identifier(column1),
                    SQL.identifier(column2), self.company_ids, self._survives(table, 'a'))):
                found.add(table)
        self.cr.execute(SQL(
            "INSERT INTO %s (tbl, id, gen) SELECT tbl, id, 0 FROM %s ON CONFLICT DO NOTHING RETURNING tbl",
            SQL.identifier(DOOMED), SQL.identifier(EXTRA)))
        found.update(row[0] for row in self.cr.fetchall())

        gen = 0
        while found:
            self.cr.execute(SQL("ANALYZE %s", SQL.identifier(DOOMED)))
            found_next = set()
            for target in found:
                for edge in self.edges_to[target]:
                    if (edge.action != 'c' or edge.table in SYSTEM_TABLES or edge.table == 'res_company'
                            or 'id' not in self.columns[edge.table]):
                        continue
                    if self._insert(edge.table, gen + 1, SQL(
                            "SELECT a.id FROM %s a JOIN %s d ON d.tbl = %s AND d.gen = %s AND d.id = %s"
                            " WHERE NOT %s",
                            SQL.identifier(edge.table), SQL.identifier(DOOMED), target, gen,
                            SQL.identifier('a', edge.column), self._survives(edge.table, 'a'))):
                        found_next.add(edge.table)
            for table, model_column, id_column in POLYMORPHIC:
                if table not in self.tables:
                    continue
                if self._insert(table, gen + 1, SQL(
                        "SELECT a.id FROM %s a JOIN %s m ON m.model = %s"
                        " JOIN %s d ON d.tbl = m.tbl AND d.gen = %s AND d.id = %s",
                        SQL.identifier(table), SQL.identifier(MODELS), SQL.identifier('a', model_column),
                        SQL.identifier(DOOMED), gen, SQL.identifier('a', id_column))):
                    found_next.add(table)
            # A record's email alias goes with it.
            for table in self._alias_tables() & found:
                if self._insert('mail_alias', gen + 1, SQL(
                        "SELECT a.alias_id AS id FROM %s a JOIN %s d ON d.tbl = %s AND d.gen = %s AND d.id = a.id"
                        " WHERE a.alias_id IS NOT NULL AND a.alias_id NOT IN (SELECT id FROM %s WHERE tbl = 'mail_alias')",
                        SQL.identifier(table), SQL.identifier(DOOMED), table, gen, SQL.identifier(KEPT))):
                    found_next.add('mail_alias')
            found = found_next
            gen += 1

    def _alias_tables(self):
        """Tables whose records each have an email alias of their own."""
        return {
            table for table, models in self.models.items()
            if 'alias_id' in self.columns[table]
            and any('mail.alias' in model._inherits for model in models)
        }

    def _settle(self):
        """Look for records that stay but require a doomed one. Returns whether
        the plan changed (and has to be worked out again)."""
        changed = False
        self.conflicts = []
        for target in self.counts():
            # An alias shared with a record that stays simply stays with it.
            can_keep = target == 'mail_alias' or self._can_keep(target)
            for edge in self.edges_to[target]:
                if not edge.required or 'id' not in self.columns[edge.table]:
                    continue
                if edge.table == 'res_users' and edge.column == 'company_id':
                    continue  # users are moved to another company first
                self.cr.execute(SQL(
                    "SELECT a.id, d.id, %s FROM %s a JOIN %s d ON d.tbl = %s AND d.id = %s WHERE NOT %s",
                    self._survives(edge.table, 'a'), SQL.identifier(edge.table), SQL.identifier(DOOMED),
                    target, SQL.identifier('a', edge.column), self._is_in(DOOMED, edge.table, 'a')))
                rows = self.cr.fetchall()
                if not rows:
                    continue
                if can_keep:
                    # Another company's record, or a shared one in its own right
                    # (it can be archived), keeps it. Mere company-less rows
                    # (e.g. stock at the shared Customers location) don't.
                    standalone = target == 'mail_alias' or bool(self._active_column(edge.table))
                    changed |= self._remember(
                        KEPT, target, {row[1] for row in rows if row[2] or standalone})
                    if not standalone:
                        changed |= self._remember(EXTRA, edge.table, {row[0] for row in rows if not row[2]})
                    continue
                conflicts = [(record, doomed) for record, doomed, survives in rows if survives]
                if conflicts:
                    self.conflicts.append((edge, conflicts))
                changed |= self._remember(EXTRA, edge.table, {row[0] for row in rows if not row[2]})
        return changed

    def _remember(self, name, table, ids):
        if not ids:
            return False
        self.cr.execute(SQL(
            "INSERT INTO %s (tbl, id, gen) SELECT %s, unnest(%s), 0 ON CONFLICT DO NOTHING",
            SQL.identifier(name), table, list(ids)))
        return bool(self.cr.rowcount)

    # ------------------------------------------------------------------
    # Results
    # ------------------------------------------------------------------
    def counts(self, name=DOOMED):
        """{table: number of records} in the plan."""
        self.cr.execute(SQL("SELECT tbl, count(*) FROM %s GROUP BY tbl", SQL.identifier(name)))
        return dict(self.cr.fetchall())

    def ids(self, table, name=DOOMED):
        self.cr.execute(SQL("SELECT id FROM %s WHERE tbl = %s ORDER BY id", SQL.identifier(name), table))
        return [row[0] for row in self.cr.fetchall()]

    def _links(self):
        """Optional links from records that stay to doomed ones."""
        for target in self.counts():
            for edge in self.edges_to[target]:
                if 'id' in self.columns[edge.table] and not edge.required:
                    yield edge, SQL(
                        "EXISTS (SELECT 1 FROM %s d WHERE d.tbl = %s AND d.id = %s) AND NOT %s",
                        SQL.identifier(DOOMED), target, SQL.identifier('a', edge.column),
                        self._is_in(DOOMED, edge.table, 'a'))

    def link_counts(self):
        """{table: number of records} that stay but lose a link."""
        result = defaultdict(int)
        for edge, condition in self._links():
            if edge.table == 'res_users':
                continue
            self.cr.execute(SQL("SELECT count(*) FROM %s a WHERE %s", SQL.identifier(edge.table), condition))
            count = self.cr.fetchone()[0]
            if count:
                result[edge.table] += count
        return dict(result)

    # ------------------------------------------------------------------
    # Archiving
    # ------------------------------------------------------------------
    def archivable(self):
        """{table: [id, ...]}: the planned records that are active now. The
        contacts of active users and of other companies stay active."""
        result = {}
        for table in self.counts():
            column = self._active_column(table)
            if not column or table == 'res_company':
                continue
            in_use = SQL("FALSE")
            if table == 'res_partner':
                in_use = SQL(
                    "(EXISTS (SELECT 1 FROM res_users u WHERE u.partner_id = a.id AND u.active)"
                    " OR EXISTS (SELECT 1 FROM res_company c WHERE c.partner_id = a.id AND c.id NOT IN %s))",
                    self.company_ids)
            self.cr.execute(SQL(
                "SELECT a.id FROM %s a JOIN %s d ON d.tbl = %s AND d.id = a.id WHERE %s AND NOT %s ORDER BY a.id",
                SQL.identifier(table), SQL.identifier(DOOMED), table,
                SQL.identifier('a', column), in_use))
            ids = [row[0] for row in self.cr.fetchall()]
            if ids:
                result[table] = ids
        return result

    def set_active(self, table, ids, active):
        """Archive or restore records directly: no emails, automations or
        "can't archive" checks, and nothing else about them changes."""
        column = self._active_column(table)
        if column and ids:
            self.cr.execute(SQL(
                "UPDATE %s SET %s = %s WHERE id IN %s",
                SQL.identifier(table), SQL.identifier(column), active, tuple(ids)))

    # ------------------------------------------------------------------
    # Deleting
    # ------------------------------------------------------------------
    def execute_delete(self):
        """Delete the doomed records, in the current transaction. Any link that
        was missed makes PostgreSQL refuse the whole deletion."""
        assert not self.conflicts
        counts = self.counts()
        doomed = SQL.identifier(DOOMED)

        for table in self.counts(KEPT):
            self._release_kept(table)
        tree_tables = {
            edge.table for edge, _condition in self._links()
            if edge.table == edge.target and 'parent_path' in self.columns[edge.table]
        }
        for edge, condition in self._links():
            self.cr.execute(SQL(
                "UPDATE %s a SET %s = NULL WHERE %s",
                SQL.identifier(edge.table), SQL.identifier(edge.column), condition))
        for target in counts:
            for edge in self.edges_to[target]:
                if 'id' not in self.columns[edge.table] and edge.action != 'c':
                    self.cr.execute(SQL(
                        "DELETE FROM %s a USING %s d WHERE d.tbl = %s AND d.id = %s",
                        SQL.identifier(edge.table), doomed, target, SQL.identifier('a', edge.column)))
        self._clear_company_dependent(counts)
        for table in counts:
            for model in self.models.get(table, ()):
                if not model._transient:
                    self.env['ir.default'].discard_records(model.browse(self.ids(table)))
        self.env.flush_all()

        files = []
        if 'ir_attachment' in counts:
            self.cr.execute(SQL(
                "SELECT DISTINCT a.store_fname FROM ir_attachment a JOIN %s d"
                " ON d.tbl = 'ir_attachment' AND d.id = a.id WHERE a.store_fname IS NOT NULL", doomed))
            files = [row[0] for row in self.cr.fetchall()]
        self._drop_sequences()

        # One statement, so records that refer to each other go together:
        # foreign keys are checked once all of it is done.
        self.cr.execute(SQL("WITH %s SELECT 1", SQL(", ").join(
            SQL("%s AS (DELETE FROM %s t USING %s d WHERE d.tbl = %s AND d.id = t.id)",
                SQL.identifier(f'del_{index}'), SQL.identifier(table), doomed, table)
            for index, table in enumerate(sorted(counts)))))

        self.env.invalidate_all(flush=False)
        for table in tree_tables:
            for model in self.models[table]:
                model._parent_store_compute()
        for file_name in files:
            self.env['ir.attachment']._file_delete(file_name)
        self.env.registry.clear_all_caches()

    def _release_kept(self, table):
        """Kept records are archived and no longer tied to a company."""
        ids = self.ids(table, KEPT)
        if table in self.owner_column:
            self.cr.execute(SQL(
                "UPDATE %s SET company_id = NULL WHERE id IN %s AND company_id IN %s",
                SQL.identifier(table), tuple(ids), self.company_ids))
        if table == 'res_partner':
            self.cr.execute(SQL(
                "SELECT partner_id FROM res_users WHERE active AND partner_id IN %s"
                " UNION SELECT partner_id FROM res_company WHERE partner_id IN %s AND id NOT IN %s",
                tuple(ids), tuple(ids), self.company_ids))
            in_use = {row[0] for row in self.cr.fetchall()}
            ids = [partner_id for partner_id in ids if partner_id not in in_use]
        self.set_active(table, ids, False)

    def _clear_company_dependent(self, counts):
        """Company-dependent fields are one JSON value per company: drop the
        companies' own values, and other companies' links to doomed records."""
        keys = [str(company_id) for company_id in self.company_ids]
        for table in self.tables:
            done = set()
            for model in self.models.get(table, ()):
                for field in model._fields.values():
                    if (not field.company_dependent or not field.store or field.name in done
                            or field.name not in self.columns[table]):
                        continue
                    done.add(field.name)
                    column = SQL.identifier(field.name)
                    self.cr.execute(SQL(
                        "UPDATE %s SET %s = NULLIF(%s - %s::text[], '{}'::jsonb) WHERE jsonb_exists_any(%s, %s::text[])",
                        SQL.identifier(table), column, column, keys, column, keys))
                    if field.type != 'many2one':
                        continue
                    target = self.env[field.comodel_name]._table
                    if target not in counts:
                        continue
                    self.cr.execute(SQL(
                        """
                        UPDATE %(table)s a
                           SET %(column)s = (
                               SELECT jsonb_object_agg(e.key, e.value)
                                 FROM jsonb_each(a.%(column)s) e
                                WHERE NOT EXISTS (SELECT 1 FROM %(doomed)s d
                                                   WHERE d.tbl = %(target)s AND to_jsonb(d.id) = e.value))
                         WHERE a.%(column)s IS NOT NULL AND EXISTS (
                               SELECT 1 FROM jsonb_each(a.%(column)s) e
                                 JOIN %(doomed)s d ON d.tbl = %(target)s AND to_jsonb(d.id) = e.value)
                        """,
                        table=SQL.identifier(table), column=column,
                        doomed=SQL.identifier(DOOMED), target=target))

    def _drop_sequences(self):
        """Drop the PostgreSQL sequences behind the doomed ir.sequence records."""
        names = ['ir_sequence_%03d' % seq_id for seq_id in self.ids('ir_sequence')]
        self.cr.execute(SQL(
            "SELECT r.sequence_id, r.id FROM ir_sequence_date_range r JOIN %s d"
            " ON d.tbl = 'ir_sequence_date_range' AND d.id = r.id", SQL.identifier(DOOMED)))
        names += ['ir_sequence_%03d_%03d' % row for row in self.cr.fetchall()]
        if names:
            self.cr.execute(SQL("DROP SEQUENCE IF EXISTS %s", SQL(', ').join(map(SQL.identifier, names))))
