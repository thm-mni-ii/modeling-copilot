"""One PostgreSQL database per person, rebuilt from the confirmed schema of a run.

Statements of a person run as their own role. It owns the tables and may do anything with them, but it is an
ordinary role: no access to other databases, roles, files or server settings. The administrator never runs anything
inside a database that a person could already use, so nothing created there is executed with more rights. The server
limits memory and temporary files (docker-compose.yaml, k3s-portainer.yaml); time and rows are limited here.
"""

import hmac
import json
import re
from asyncio import timeout
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any

import psycopg
from psycopg import postgres, sql
from psycopg.adapt import AdaptersMap
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.types.string import TextLoader

from modeling_api.core.config import settings
from modeling_api.core.errors import ApiError
from modeling_api.db.client import db
from modeling_api.db.store import Document, new_id, utcnow

LIFETIME = timedelta(days=7)
MAX_ROWS = 500
# Longest varchar of a schema; longer values only appear in results of own statements.
MAX_VALUE = 10_000
MAX_BYTES = 100 * 1024 * 1024
COMMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.DOTALL)
BLOCKED = re.compile(
    r"[\s(]*(grant|revoke|reassign|copy|load|security|"
    r"(create|alter|drop)\s+(database|role|user|group|schema|extension|tablespace|system|server|foreign|subscription|publication"
    r"|language|event|access|default|(trusted\s+)?(procedural\s+)?language)|"
    r"set\s+((session|local)\s+)?(role|session\s+authorization))\b", re.IGNORECASE)
SESSION = re.compile(r"[\s(]*(begin|start|commit|end|rollback|abort|savepoint|release|prepare|set|reset|discard)\b", re.IGNORECASE)
WRITING = ("insert", "update", "delete", "merge")
FREEING = ("delete", "drop", "truncate", "vacuum")

# Types carry the names used in the schema review; all others keep the name of PostgreSQL.
TABLES = """
SELECT json_build_object('name', t.relname, 'view', t.relkind IN ('v', 'm'),
  'columns', (SELECT coalesce(json_agg(json_build_object('name', a.attname, 'nullable', NOT a.attnotnull,
      'hasDefault', a.atthasdef OR a.attidentity <> '',
      'type', CASE a.atttypid::regtype::text WHEN 'character varying' THEN 'varchar' WHEN 'character' THEN 'char' WHEN 'numeric' THEN 'decimal'
        WHEN 'time without time zone' THEN 'time' WHEN 'timestamp without time zone' THEN 'datetime' ELSE format_type(a.atttypid, a.atttypmod) END,
      'length', CASE WHEN a.atttypid IN ('varchar'::regtype, 'bpchar'::regtype) AND a.atttypmod > 4 THEN a.atttypmod - 4 END,
      'precision', CASE WHEN a.atttypid = 'numeric'::regtype AND a.atttypmod > 4 THEN ((a.atttypmod - 4) >> 16) & 65535 END,
      'scale', CASE WHEN a.atttypid = 'numeric'::regtype AND a.atttypmod > 4 THEN (a.atttypmod - 4) & 2047 END) ORDER BY a.attnum), '[]')
    FROM pg_attribute a WHERE a.attrelid = t.oid AND a.attnum > 0 AND NOT a.attisdropped),
  'primaryKey', (SELECT coalesce(json_agg(a.attname ORDER BY k.position), '[]') FROM pg_constraint c
    CROSS JOIN unnest(c.conkey) WITH ORDINALITY AS k(number, position)
    JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.number WHERE c.conrelid = t.oid AND c.contype = 'p'),
  'uniques', (SELECT coalesce(json_agg((SELECT json_agg(a.attname ORDER BY k.position) FROM unnest(c.conkey) WITH ORDINALITY AS k(number, position)
      JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.number)), '[]') FROM pg_constraint c WHERE c.conrelid = t.oid AND c.contype = 'u'),
  'foreignKeys', (SELECT coalesce(json_agg(json_build_object(
      'columns', (SELECT json_agg(a.attname ORDER BY k.position) FROM unnest(c.conkey) WITH ORDINALITY AS k(number, position)
        JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.number),
      'references', json_build_object('table', r.relname, 'columns', (SELECT json_agg(a.attname ORDER BY k.position)
        FROM unnest(c.confkey) WITH ORDINALITY AS k(number, position)
        JOIN pg_attribute a ON a.attrelid = c.confrelid AND a.attnum = k.number))) ORDER BY c.oid), '[]')
    FROM pg_constraint c JOIN pg_class r ON r.oid = c.confrelid WHERE c.conrelid = t.oid AND c.contype = 'f'))::text
FROM pg_class t WHERE t.relnamespace = 'public'::regnamespace AND t.relkind IN ('r', 'p', 'v', 'm') ORDER BY t.relname
"""


class _TextContext:
    """Values travel as text in both directions; PostgreSQL converts and checks them."""

    adapters = AdaptersMap(psycopg.adapters)
    connection = None


for _type in postgres.types:
    _TextContext.adapters.register_loader(_type.oid, TextLoader)


def _names(owner_id: str) -> tuple[str, str]:
    """Name of role and database, and the password, derived so that nothing has to be stored."""
    if not settings.user_database_uri:
        raise ApiError(503, "DATABASE_NOT_CONFIGURED", "No PostgreSQL server is configured.")
    secret = str(conninfo_to_dict(settings.user_database_uri).get("password") or "").encode()
    digest = lambda purpose: hmac.new(secret, f"{purpose}:{owner_id}".encode(), "sha256").hexdigest()
    return f"u_{digest('name')[:32]}", digest("password")


@asynccontextmanager
async def _admin(database: str | None = None) -> AsyncIterator[psycopg.AsyncConnection]:
    uri = make_conninfo(settings.user_database_uri, connect_timeout=5, **({"dbname": database} if database else {}))
    async with await psycopg.AsyncConnection.connect(uri, autocommit=True) as connection:
        yield connection


async def _lock(admin: psycopg.AsyncConnection, name: str) -> None:
    """Held until the connection closes; builds and clean-up of one database never overlap."""
    await admin.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (name,))


async def build(owner_id: str, generation_id: str, statements: list[str], source: str) -> None:
    script = ";\n".join(statements)
    try:
        await _build(owner_id, generation_id, statements)
    except ApiError as error:
        await _log(owner_id, generation_id, source, script, error=error.message)
        raise
    await _log(owner_id, generation_id, source, script, rowCount=None)


async def _build(owner_id: str, generation_id: str, statements: list[str]) -> None:
    """Create the database under another name first, so that an error leaves the current one untouched."""
    name, password = _names(owner_id)
    role, database, draft = sql.Identifier(name), sql.Identifier(name), sql.Identifier(f"new_{name}")
    try:
        async with timeout(60), _admin() as admin:
            await _lock(admin, name)
            await _ensure_role(admin, name, password)
            await admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(draft))
            await admin.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(draft))
            await admin.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(draft))
            async with _admin(f"new_{name}") as target, target.transaction():
                # Large objects would be a way to store data outside the tables.
                await target.execute("REVOKE EXECUTE ON FUNCTION lo_create(oid), lo_creat(integer), lo_from_bytea(oid, bytea) FROM PUBLIC")
                await target.execute(sql.SQL("GRANT CREATE ON SCHEMA public TO {}").format(role))
                await target.execute(sql.SQL("SET LOCAL ROLE {}").format(role))
                for statement in statements:
                    await target.execute(statement)
            await admin.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(draft, role))
            await admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(database))
            await admin.execute(sql.SQL("ALTER DATABASE {} RENAME TO {}").format(draft, database))
            now = utcnow()
            await db.user_databases.replace_one({"_id": owner_id}, {
                "generationId": generation_id, "database": name, "builtAt": now, "expiresAt": now + LIFETIME}, upsert=True)
    except psycopg.OperationalError as error:
        raise _unavailable() from error
    except TimeoutError as error:
        raise ApiError(503, "DATABASE_TIMEOUT", "Creating the database took too long.") from error
    except psycopg.Error as error:
        raise ApiError(422, "DATABASE_REJECTED", _message(error)) from error


async def _ensure_role(admin: psycopg.AsyncConnection, name: str, password: str) -> None:
    if not await (await admin.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,))).fetchone():
        await admin.execute(sql.SQL("CREATE ROLE {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS").format(sql.Identifier(name)))
    await admin.execute(sql.SQL("ALTER ROLE {} LOGIN CONNECTION LIMIT 5 PASSWORD {}").format(sql.Identifier(name), sql.Literal(password)))
    await admin.execute("REVOKE ALL ON DATABASE postgres, template1 FROM PUBLIC")


async def active(owner_id: str, generation_id: str) -> Document | None:
    """The database of the person if it was built from this run and still exists."""
    return await db.user_databases.find_one({"_id": owner_id, "generationId": generation_id, "expiresAt": {"$gt": utcnow()}})


async def clean_up() -> None:
    """Drop expired databases, and any that no document knows, for example after an interrupted build."""
    if not settings.user_database_uri:
        return
    await db.user_databases.delete_many({"expiresAt": {"$lte": utcnow()}})
    async with _admin() as admin:
        found = await (await admin.execute(r"SELECT rolname FROM pg_roles WHERE rolname LIKE 'u\_%'")).fetchall()
    for (name,) in found:
        async with _admin() as admin:
            await _lock(admin, name)
            if await db.user_databases.find_one({"database": name}):
                continue
            for database in (name, f"new_{name}"):
                await admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(database)))
            await admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(name)))


def _unavailable() -> ApiError:
    return ApiError(503, "DATABASE_UNAVAILABLE", "The database cannot be reached. If this continues, reset it.")


def _message(error: psycopg.Error) -> str:
    if isinstance(error, psycopg.errors.QueryCanceled):
        return "The statement took too long and was stopped."
    if "multiple commands" in str(error):
        return "Run one statement at a time."
    return " ".join(filter(None, (error.diag.message_primary or str(error).strip(), error.diag.message_detail, error.diag.message_hint)))


@asynccontextmanager
async def _connection(owner_id: str, *, read_only: bool = False) -> AsyncIterator[psycopg.AsyncConnection]:
    """Connect as the person and turn every error of the database into an answer for them."""
    name, password = _names(owner_id)
    # A new connection per request resets everything a statement could have changed in its session.
    uri = make_conninfo(settings.user_database_uri, user=name, password=password, dbname=name, connect_timeout=5,
                        options="-c statement_timeout=5000 -c lock_timeout=2000 -c idle_in_transaction_session_timeout=10000"
                                f" -c default_transaction_read_only={'on' if read_only else 'off'}")
    try:
        async with timeout(15), await psycopg.AsyncConnection.connect(uri, autocommit=True, context=_TextContext()) as connection:
            yield connection
    except TimeoutError as error:
        raise ApiError(422, "STATEMENT_REJECTED", "The statement took too long and was stopped.") from error
    except psycopg.errors.ReadOnlySqlTransaction as error:
        raise ApiError(422, "DATABASE_FULL", "The database is full. Delete rows or tables, or reset it.") from error
    except psycopg.Error as error:
        if error.sqlstate is None:
            raise _unavailable() from error
        raise ApiError(422, "STATEMENT_REJECTED", _message(error)) from error


async def _run(owner_id: str, statement: str | sql.Composed, *, rows: bool, read_only: bool = False) -> Document:
    """Run one statement as the person. `rows` reads row by row, so that a huge result never fills the memory."""
    result: Document = {"columns": [], "rows": [], "rowCount": None, "truncated": False, "command": None}
    async with _connection(owner_id, read_only=read_only) as connection:
        cursor = connection.cursor()
        if not rows:
            # Prepared statements allow a single command only, and so does stream().
            await cursor.execute(statement, prepare=True)
            return result | {"rowCount": cursor.rowcount}
        stream = cursor.stream(statement)
        try:
            async for row in stream:
                if len(result["rows"]) < MAX_ROWS:
                    result["rows"].append([value if value is None else str(value)[:MAX_VALUE] for value in row])
                # The rest is read and dropped: stopping early would undo a statement that also changes rows.
                else:
                    result["truncated"] = True
                    if isinstance(statement, sql.Composed) or _kind(statement) in ("select", "values", "table"):
                        break
        except psycopg.ProgrammingError as error:
            if error.sqlstate is not None:
                raise
            # stream() reports a successful statement without a result, such as CREATE TABLE, this way.
            return result | {"command": _kind(statement).upper()}
        await stream.aclose()
        return result | {"columns": [column.name for column in cursor.description or []]}


def _kind(statement: str) -> str:
    match = re.match(r"[\s(]*([a-z]+)", COMMENT.sub(" ", statement), re.IGNORECASE)
    return match[1].lower() if match else ""


async def _is_full(owner_id: str) -> bool:
    size = await _run(owner_id, "SELECT pg_database_size(current_database())", rows=True)
    return int(size["rows"][0][0]) > MAX_BYTES


async def _log(owner_id: str, generation_id: str, source: str, statement: str, **outcome: Any) -> None:
    """Kept permanently: rows entered by hand and failed attempts cannot be derived again."""
    await db.database_activity.insert_one({
        "_id": new_id(), "ownerId": owner_id, "generationId": generation_id, "at": utcnow(), "source": source, "sql": statement, **outcome})


async def execute(owner_id: str, generation_id: str, source: str, statement: str | sql.Composed) -> Document:
    """Run a statement and log it with its outcome. Actions in the tables become statements too, so the log shows exactly what ran."""
    if isinstance(statement, sql.Composed):
        statement = statement.as_string(None)
    kind = _kind(statement)
    try:
        _require_allowed(kind, statement)
        # A full database can still be read and emptied.
        read_only = kind not in FREEING and await _is_full(owner_id)
        # Without RETURNING there are no rows, and execute() then knows how many were changed.
        rows = kind not in WRITING or (source != "ui" and re.search(r"\breturning\b", statement, re.IGNORECASE) is not None)
        result = await _run(owner_id, statement, rows=rows, read_only=read_only)
    except ApiError as error:
        await _log(owner_id, generation_id, source, statement, error=error.message)
        raise
    count = None if result["command"] else result["rowCount"] if result["rowCount"] is not None else len(result["rows"])
    await _log(owner_id, generation_id, source, statement, rowCount=count)
    return result


def _require_allowed(kind: str, statement: str) -> None:
    if not kind:
        raise ApiError(422, "STATEMENT_REJECTED", "Enter an SQL statement.")
    if BLOCKED.match(COMMENT.sub(" ", statement)):
        # The rights of the role are the actual protection; this gives a clearer answer.
        raise ApiError(422, "STATEMENT_NOT_ALLOWED", "Rights, roles, databases, server settings and files cannot be changed here.")
    if SESSION.match(COMMENT.sub(" ", statement)):
        raise ApiError(422, "STATEMENT_NOT_ALLOWED", "Every statement runs and is saved on its own, so transactions and session settings have no effect here.")


async def activity(owner_id: str, generation_id: str) -> list[Document]:
    """The newest entries of the log, oldest first."""
    found = await db.database_activity.find({"ownerId": owner_id, "generationId": generation_id}).sort("at", -1).to_list(MAX_ROWS)
    return [{"id": entry["_id"], **{name: entry.get(name) for name in ("at", "source", "sql", "error", "rowCount")}} for entry in reversed(found)]


async def tables(owner_id: str) -> list[Document]:
    """The tables as they are now; the person may have changed them since the database was built."""
    async with _connection(owner_id) as connection:
        found = await (await connection.execute(TABLES)).fetchall()
    return [json.loads(table) for (table,) in found]


async def _table(owner_id: str, name: str) -> Document:
    table = next((table for table in await tables(owner_id) if table["name"] == name), None)
    if table is None:
        raise ApiError(404, "TABLE_NOT_FOUND", "The database has no such table.")
    return table


def _columns(table: Document, values: Document) -> list[sql.Identifier]:
    if not set(values) <= {column["name"] for column in table["columns"]}:
        raise ApiError(422, "COLUMN_NOT_FOUND", "The table has no such column.")
    return [sql.Identifier(name) for name in values]


def _condition(table: Document, key: Document) -> sql.Composed:
    if not key or set(key) != set(table["primaryKey"]) or None in key.values():
        raise ApiError(422, "KEY_REQUIRED", "The primary key of the row is required.")
    return sql.SQL(" AND ").join(sql.SQL("{} = {}").format(column, sql.Literal(value)) for column, value in zip(_columns(table, key), key.values(), strict=True))


async def rows(owner_id: str, name: str) -> Document:
    table = await _table(owner_id, name)
    names = [column["name"] for column in table["columns"]]
    statement = sql.SQL("SELECT {} FROM {}").format(sql.SQL(", ").join(map(sql.Identifier, names)), sql.Identifier(name))
    if table["primaryKey"]:
        statement += sql.SQL(" ORDER BY {}").format(sql.SQL(", ").join(map(sql.Identifier, table["primaryKey"])))
    result = await _run(owner_id, statement, rows=True)
    count = await _run(owner_id, sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(name)), rows=True)
    return result | {"columns": names, "rowCount": int(count["rows"][0][0])}


def insert_statement(table: Document, values: Document) -> sql.Composed:
    name, columns = sql.Identifier(table["name"]), _columns(table, values)
    return sql.SQL("INSERT INTO {} DEFAULT VALUES").format(name) if not values else sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        name, sql.SQL(", ").join(columns), sql.SQL(", ").join(map(sql.Literal, values.values())))


def update_statement(table: Document, key: Document, values: Document) -> sql.Composed:
    condition = _condition(table, key)
    assignments = sql.SQL(", ").join(
        sql.SQL("{} = {}").format(column, sql.Literal(value)) for column, value in zip(_columns(table, values), values.values(), strict=True))
    return sql.SQL("UPDATE {} SET {} WHERE {}").format(sql.Identifier(table["name"]), assignments, condition)


def delete_statement(table: Document, key: Document) -> sql.Composed:
    return sql.SQL("DELETE FROM {} WHERE {}").format(sql.Identifier(table["name"]), _condition(table, key))


def select_statement(table: Document, columns: list[str], where: Document) -> sql.Composed:
    condition = sql.SQL(" AND ").join(sql.SQL("{} = {}").format(column, sql.Literal(value)) for column, value in zip(_columns(table, where), where.values(), strict=True))
    return sql.SQL("SELECT {} FROM {} WHERE {}").format(sql.SQL(", ").join(_columns(table, dict.fromkeys(columns))), sql.Identifier(table["name"]), condition)


async def attempt(owner_id: str, generation_id: str, statements: list[sql.Composed], *, keep: bool) -> list[Document]:
    """Run statements up to the first one the database refuses. Unless they are kept, nothing of them remains, not even in the log."""
    results: list[Document] = []
    read_only = keep and await _is_full(owner_id)
    async with _connection(owner_id, read_only=read_only) as connection, connection.transaction(force_rollback=not keep):
        for statement in statements:
            result: Document = {"error": None, "code": None, "rows": []}
            try:
                async with connection.transaction():
                    cursor = await connection.execute(statement, prepare=False)
                    if cursor.description:
                        names = [column.name for column in cursor.description]
                        result["rows"] = [dict(zip(names, row, strict=True)) for row in await cursor.fetchmany(MAX_ROWS)]
            except (psycopg.errors.ReadOnlySqlTransaction, psycopg.OperationalError):
                raise
            except psycopg.Error as error:
                result |= {"error": _message(error), "code": error.sqlstate}
            results.append(result | {"rowCount": cursor.rowcount if result["error"] is None else None})
            if result["error"]:
                break
    if keep:
        for statement, result in zip(statements, results):
            outcome = {"error": result["error"]} if result["error"] else {"rowCount": result["rowCount"]}
            await _log(owner_id, generation_id, "ui", statement.as_string(None), **outcome)
    return results


async def insert_row(owner_id: str, generation_id: str, name: str, values: Document) -> None:
    await execute(owner_id, generation_id, "ui", insert_statement(await _table(owner_id, name), values))


async def insert_generated(owner_id: str, generation_id: str, name: str, items: list[Document]) -> list[Document]:
    """Insert every row on its own and return the rejected ones with the reason; the log gets one entry for all others."""
    if not items:
        return []
    table, columns = sql.Identifier(name), list(items[0])
    head = sql.SQL("INSERT INTO {} ({}) VALUES ").format(table, sql.SQL(", ").join(map(sql.Identifier, columns)))
    values = [sql.SQL("({})").format(sql.SQL(", ").join(sql.Literal(None if row[column] is None else str(row[column])) for column in columns)) for row in items]
    accepted, rejected = [], []
    read_only = await _is_full(owner_id)
    async with _connection(owner_id, read_only=read_only) as connection:
        for row, value in zip(items, values, strict=True):
            try:
                await connection.execute(head + value, prepare=False)
            except (psycopg.errors.ReadOnlySqlTransaction, psycopg.OperationalError):
                raise
            except psycopg.Error as error:
                rejected.append({"values": row, "error": _message(error)})
                await _log(owner_id, generation_id, "generated", (head + value).as_string(None), error=_message(error))
            else:
                accepted.append(value)
        if accepted:
            # The rows bring their own numbers; without this, the next entry would get one that is already taken.
            found = await connection.execute("SELECT attname FROM pg_attribute WHERE attrelid = format('%%I', %s::text)::regclass AND attidentity <> ''", (name,))
            for (column,) in await found.fetchall():
                await connection.execute(sql.SQL("SELECT setval(pg_get_serial_sequence(format('%I', {}), {}), GREATEST(max({}), 1)) FROM {}").format(
                    sql.Literal(name), sql.Literal(column), sql.Identifier(column), table), prepare=False)
    if accepted:
        await _log(owner_id, generation_id, "generated", (head + sql.SQL(", ").join(accepted)).as_string(None), rowCount=len(accepted))
    return rejected


async def update_row(owner_id: str, generation_id: str, name: str, key: Document, values: Document) -> None:
    table = await _table(owner_id, name)
    if not values:
        _condition(table, key)
        return
    _require_found(await execute(owner_id, generation_id, "ui", update_statement(table, key, values)))


async def delete_row(owner_id: str, generation_id: str, name: str, key: Document) -> None:
    _require_found(await execute(owner_id, generation_id, "ui", delete_statement(await _table(owner_id, name), key)))


def _require_found(result: Document) -> None:
    if not result["rowCount"]:
        raise ApiError(404, "ROW_NOT_FOUND", "This row no longer exists.")


async def alter_table(owner_id: str, generation_id: str, name: str, columns: list[Document], primary_key: list[str] | None, allow_loss: bool) -> None:
    """Change column types and the primary key. Values that would not survive are reported first; everything else is left to the database."""
    table = await _table(owner_id, name)
    names = _columns(table, {column["name"]: None for column in columns})
    # One statement, so that a rejected key leaves the table as it was.
    key_changes = await _key_changes(owner_id, table, primary_key) if primary_key and set(primary_key) != set(table["primaryKey"]) else []
    types = [_type(column) for column in columns]
    if not allow_loss:
        lost = [f'{count} in "{column["name"]}"' for column, identifier, new in zip(columns, names, types, strict=True)
                if (count := await _count_lost(owner_id, name, column["name"], identifier, new))]
        if lost:
            raise ApiError(409, "VALUES_WOULD_CHANGE", f"Values that do not fit the new type would be cut off or changed: {', '.join(lost)}. This cannot be undone.")
    changes = [sql.SQL("ALTER COLUMN {0} TYPE {1} USING {0}::{1}").format(identifier, new) for identifier, new in zip(names, types, strict=True)] + key_changes
    if not changes:
        return
    await execute(owner_id, generation_id, "ui", sql.SQL("ALTER TABLE {} {}").format(sql.Identifier(name), sql.SQL(", ").join(changes)))
    if key_changes:
        # Rows rejected and designs checked under the former key say nothing about this one.
        await db.user_databases.update_one({"_id": owner_id, "generationId": generation_id}, {"$set": {"keysChangedAt": utcnow()}})


async def _key_changes(owner_id: str, table: Document, primary_key: list[str]) -> list[sql.Composed]:
    former = set(table["primaryKey"])
    referencing = [other["name"] for other in await tables(owner_id) for link in other["foreignKeys"]
                   if link["references"]["table"] == table["name"] and set(link["references"]["columns"]) == former]
    if former and referencing:
        # Keeping the former key unique for them would keep its limits as well, so nothing would be gained.
        raise ApiError(409, "KEY_REFERENCED", f'The key of "{table["name"]}" cannot be changed here, because {", ".join(dict.fromkeys(referencing))} refers to it. '
                                              "Change it in the diagram and generate the database again.")
    added = sql.SQL("ADD PRIMARY KEY ({})").format(sql.SQL(", ").join(_columns(table, dict.fromkeys(primary_key))))
    if not former:
        return [added]
    found = await _run(owner_id, sql.SQL("SELECT conname FROM pg_constraint WHERE conrelid = {}::regclass AND contype = 'p'").format(
        sql.Literal(sql.Identifier(table["name"]).as_string(None))), rows=True)
    return [sql.SQL("DROP CONSTRAINT {}").format(sql.Identifier(found["rows"][0][0])), added]


def _type(column: Document) -> sql.SQL:
    """`type` is one of a fixed list and the rest are numbers, so nothing else can get into the statement."""
    name = {"decimal": "numeric", "datetime": "timestamp"}.get(column["type"], column["type"])
    if column["type"] in ("varchar", "char") and column["length"] is not None:
        return sql.SQL(f"{name}({column['length']:d})")
    if column["type"] == "decimal" and column["precision"] is not None:
        return sql.SQL(f"{name}({column['precision']:d}, {column['scale'] or 0:d})")
    return sql.SQL(name)


async def _count_lost(owner_id: str, table: str, name: str, column: sql.Identifier, new: sql.SQL) -> int:
    """Count values that differ after converting them to the new type and back."""
    source = sql.Identifier(table)
    old = await _run(owner_id, sql.SQL("SELECT format_type(atttypid, atttypmod) FROM pg_attribute WHERE attrelid = {}::regclass AND attname = {}").format(
        sql.Literal(source.as_string(None)), sql.Literal(name)), rows=True)
    checks = [sql.SQL("SELECT count(*) FROM {1} WHERE {0}::{2}::{3}::text IS DISTINCT FROM {0}::text").format(column, source, new, sql.SQL(old["rows"][0][0])),
              # There is no way back, for example from time to datetime: every value loses something.
              sql.SQL("SELECT count({0}::{2}) FROM {1}").format(column, source, new)]
    for check in checks:
        try:
            return int((await _run(owner_id, check, rows=True))["rows"][0][0])
        except ApiError:
            continue
    # Not convertible at all: the statement itself then fails with the reason and is logged.
    return 0
