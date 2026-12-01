import os

import duckdb

DB_PATH = "data/evidence.duckdb"
TABLES = ["metrics", "logs", "log_examples", "edges"]


def build():
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    con = duckdb.connect(DB_PATH)
    for table in TABLES:
        con.execute(f"CREATE TABLE {table} AS SELECT * FROM 'data/processed/{table}.parquet'")
        count = con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        print(f"{table:13s} {count:8d} rows")
    con.close()


if __name__ == "__main__":
    build()
