"""Write the neutral schema as SQL. Whatever differs between databases is settled here."""
from sqlalchemy import (CHAR, Boolean, Column, Date, DateTime, ForeignKeyConstraint, Identity, Integer, MetaData, Numeric,
                        PrimaryKeyConstraint, String, Table, Time, UniqueConstraint)
from sqlalchemy.dialects import mysql, postgresql
from sqlalchemy.schema import AddConstraint, CreateTable, sort_tables_and_constraints

# Another SQLAlchemy dialect needs an entry here, a check of its key and type rules, and a run in a real database.
DIALECTS = {"postgresql": postgresql.dialect, "mysql": mysql.dialect}
# InnoDB indexes hold 3072 bytes, utf8mb4 needs up to 4 bytes per character.
MYSQL_INDEX_CHARACTERS = 3072 // 4


def build_metadata(schema: dict, dialect: str) -> MetaData:
    widest, indexed = 1, set()
    for table in schema["tables"]:
        groups = [table["primaryKey"], *table["uniques"], *(key["columns"] for key in table["foreignKeys"])]
        widest = max(widest, *(len(group) for group in groups))
        indexed.update((table["name"], name) for group in groups for name in group)
    # DateTime becomes TIMESTAMP in PostgreSQL, which has no DATETIME.
    types = {"integer": Integer(), "boolean": Boolean(), "date": Date(), "time": Time(), "datetime": DateTime()}
    options = {}
    if dialect == "mysql":
        # The default collation treats ü and u as equal.
        options = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_bin"}
    longest_key = MYSQL_INDEX_CHARACTERS // widest

    def column_type(column: dict, is_key: bool):
        if column["type"] == "char":
            return CHAR(column["length"])
        if column["type"] == "varchar":
            length = column["length"]
            if dialect == "mysql" and is_key and length > longest_key:
                if length > 255:
                    raise ValueError(f"{column['name']} is part of a key and may have at most {longest_key} characters in MySQL")
                # The usual 255 are too long only for keys of four and more columns.
                length = longest_key
            return String(length)
        if column["type"] == "decimal":
            return Numeric(column["precision"], column["scale"])
        return types[column["type"]]

    metadata = MetaData()
    for table in schema["tables"]:
        own_key = {column["name"] for column in table["columns"] if column["technical"]} - {
            name for key in table["foreignKeys"] for name in key["columns"]}
        columns = []
        for column in table["columns"]:
            generated = [Identity()] if column["name"] in own_key else []
            columns.append(Column(column["name"], column_type(column, (table["name"], column["name"]) in indexed), *generated,
                                  nullable=column["nullable"], autoincrement=bool(generated)))
        constraints = [PrimaryKeyConstraint(*table["primaryKey"])]
        constraints += [UniqueConstraint(*names) for names in table["uniques"]]
        constraints += [ForeignKeyConstraint(key["columns"], [f"{key['references']['table']}.{name}" for name in key["references"]["columns"]],
                                             name=f"fk_{table['name'].encode()[:50].decode(errors='ignore')}_{number}")
                        for number, key in enumerate(table["foreignKeys"], 1)]
        Table(table["name"], metadata, *columns, *constraints, **options)
    return metadata


def render(schema: dict, dialect: str) -> list[str]:
    """Statements in the order in which they have to run; circular foreign keys follow at the end."""
    target = DIALECTS[dialect]()
    statements = []
    # MetaData keeps insertion order, so equal schemas give equal scripts.
    for table, constraints in sort_tables_and_constraints(list(build_metadata(schema, dialect).tables.values())):
        if table is None:
            statements += [AddConstraint(constraint) for constraint in sorted(constraints, key=lambda item: item.name)]
        else:
            statements.append(CreateTable(table, include_foreign_key_constraints=sorted(constraints, key=lambda item: item.name)))
    return [str(statement.compile(dialect=target)).strip() + ";" for statement in statements]
