import duckdb


def connect_to_nba_catalog(
    catalog_url: str,
) -> duckdb.DuckDBPyConnection:
    """
    Connect to the public NBA DuckDB catalog.

    The connection is created in memory.
    Remote data is queried directly from the catalog.
    """

    if not catalog_url.startswith("https://"):
        raise ValueError("Only HTTPS catalog URLs are supported.")

    if "'" in catalog_url:
        raise ValueError("Invalid catalog URL.")

    connection = duckdb.connect(database=":memory:")

    try:
        connection.execute("INSTALL httpfs")
        connection.execute("LOAD httpfs")

        connection.execute(f"ATTACH '{catalog_url}' AS nba")

        return connection

    except Exception:
        connection.close()
        raise
