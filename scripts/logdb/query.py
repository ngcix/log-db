"""Read-only access: bounded queries and JSON output."""
import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import duckdb


def quote_identifier(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def connect(database_path: str, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    """Open a DuckDB database (created when missing, unless read_only)."""
    connection = duckdb.connect(database_path, read_only=read_only)
    # DuckDB's own progress bar would write to stdout, which must stay pure JSON.
    connection.execute("SET enable_progress_bar = false")
    return connection


@dataclass(frozen=True)
class QueryResult:
    columns: tuple[str, ...]
    rows: list[tuple[Any, ...]]
    truncated: bool


def fetch_rows(
    connection: duckdb.DuckDBPyConnection,
    sql: str,
    parameters: Sequence[Any] = (),
    *,
    max_rows: int = 100,
) -> QueryResult:
    """Execute one row-producing statement and return bounded results."""
    if max_rows < 1:
        raise ValueError("max_rows must be at least 1")

    if len(connection.extract_statements(sql)) != 1:
        raise ValueError("Exactly one SQL statement is required")

    result = connection.execute(sql, parameters)
    if result.description is None:
        raise ValueError("The query must return rows")

    rows = result.fetchmany(max_rows + 1)
    truncated = len(rows) > max_rows
    if truncated:
        rows.pop()

    return QueryResult(
        columns=tuple(column[0] for column in result.description),
        rows=rows,
        truncated=truncated,
    )


def run_query(database_path: str, sql: str, *, max_rows: int = 100) -> QueryResult:
    connection = connect(database_path, read_only=True)
    try:
        return fetch_rows(connection, sql, max_rows=max_rows)
    finally:
        connection.close()


def _table_columns(connection: duckdb.DuckDBPyConnection, table_name: str) -> dict[str, str]:
    description = connection.execute(f"DESCRIBE {quote_identifier(table_name)}").fetchall()
    return {str(column[0]).casefold(): str(column[0]) for column in description}


def _add_filter_conditions(
    conditions: list[str],
    parameters: list[Any],
    filters: Sequence[tuple[str, str]],
    columns: dict[str, str],
    table_name: str,
) -> None:
    """Add case-insensitive regex filters on columns."""
    for requested_column, pattern in filters:
        column_name = columns.get(requested_column.casefold())
        if column_name is None:
            raise ValueError(f"Unknown column {requested_column!r} in table {table_name!r}")
        conditions.append(
            f"regexp_matches(CAST({quote_identifier(column_name)} AS VARCHAR), ?, 'i')"
        )
        parameters.append(pattern)


def _filtered_select(
    database_path: str,
    table_name: str,
    filters: Sequence[tuple[str, str]],
    conditions: list[str],
    parameters: list[Any],
    order: str,
    max_rows: int,
) -> QueryResult:
    connection = connect(database_path, read_only=True)
    try:
        columns = _table_columns(connection, table_name)
        _add_filter_conditions(conditions, parameters, filters, columns, table_name)
        sql = f"SELECT * FROM {quote_identifier(table_name)}"
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += f" ORDER BY line_no {order}"
        return fetch_rows(connection, sql, parameters, max_rows=max_rows)
    finally:
        connection.close()


def run_search(
    database_path: str,
    table_name: str,
    filters: Sequence[tuple[str, str]],
    *,
    max_rows: int = 100,
    from_line: int | None = None,
    to_line: int | None = None,
) -> QueryResult:
    """Search with AND-combined regex filters and an optional line_no range."""
    conditions: list[str] = []
    parameters: list[Any] = []
    if from_line is not None:
        conditions.append("line_no >= ?")
        parameters.append(from_line)
    if to_line is not None:
        conditions.append("line_no <= ?")
        parameters.append(to_line)
    return _filtered_select(
        database_path, table_name, filters, conditions, parameters, "ASC", max_rows
    )


def run_next(
    database_path: str,
    table_name: str,
    line_no: int,
    filters: Sequence[tuple[str, str]],
    *,
    max_rows: int = 100,
) -> QueryResult:
    """Return records after a line, nearest first."""
    return _filtered_select(
        database_path, table_name, filters, ["line_no > ?"], [line_no], "ASC", max_rows
    )


def run_previous(
    database_path: str,
    table_name: str,
    line_no: int,
    filters: Sequence[tuple[str, str]],
    *,
    max_rows: int = 100,
) -> QueryResult:
    """Return records before a line, nearest first."""
    return _filtered_select(
        database_path, table_name, filters, ["line_no < ?"], [line_no], "DESC", max_rows
    )


def get_tables(database_path: str) -> list[dict[str, Any]]:
    """List tables with their columns and row counts."""
    connection = connect(database_path, read_only=True)
    try:
        names = connection.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'main' ORDER BY table_name"
        ).fetchall()
        tables = []
        for (table_name,) in names:
            quoted = quote_identifier(table_name)
            columns = [
                {"name": row[0], "type": row[1]}
                for row in connection.execute(f"DESCRIBE {quoted}").fetchall()
            ]
            (row_count,) = connection.execute(f"SELECT count(*) FROM {quoted}").fetchone()
            tables.append({"name": table_name, "columns": columns, "row_count": row_count})
        return tables
    finally:
        connection.close()


def format_json(result: QueryResult) -> str:
    """Convert a QueryResult to JSON; non-JSON values (dates, decimals) become strings."""
    data = {
        "columns": result.columns,
        "rows": [dict(zip(result.columns, row)) for row in result.rows],
        "row_count": len(result.rows),
        "truncated": result.truncated,
    }
    return json.dumps(data, ensure_ascii=False, default=str)
