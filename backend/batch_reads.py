"""Several independent reads in one database round trip.

A cold professor page makes five reads that don't depend on each other, each a
network round trip. `replaying` records the SQL each read issues, `fetch_all`
sends them as one statement, and the reads then run again against the results,
so their own row handling is the code that runs, not a copy of it.

Each result set comes back as JSON text and is decoded to what the driver would
have returned: timestamps and dates as datetime/date, numerics as Decimal,
floats as float. The types are looked up once per SQL text per process.
"""

import json
import logging
import re
from datetime import date, datetime
from decimal import Decimal

log = logging.getLogger(__name__)

_FLOAT_OIDS = {700, 701}
_NUMERIC_OID = 1700
_TIMESTAMP_OIDS = {1114, 1184}
_DATE_OID = 1082

BATCH_TIMEOUT_MS = 2000   # the combined statement's budget; the connection's own is 5000

_column_oids = {}   # SQL text -> {column name: type oid}


_FRACTION = re.compile(r"(\.\d+)")


def _timestamp(value):
    """Postgres' JSON timestamp ('2026-12-21T18:45:00.56408+00:00') as a datetime. The fraction is padded
    to six digits: before Python 3.11, fromisoformat reads only three or six."""
    return datetime.fromisoformat(_FRACTION.sub(lambda m: m.group(1)[:7].ljust(7, "0"), value, count=1))


def _convert(value, oid):
    if value is None:
        return None
    if oid == _NUMERIC_OID:
        return value if isinstance(value, Decimal) else Decimal(str(value))
    if oid in _FLOAT_OIDS:
        return float(value)
    if oid in _TIMESTAMP_OIDS:
        return _timestamp(value)
    if oid == _DATE_OID:
        return date.fromisoformat(value)
    return value


def _oids(cur, sql, mogrified):
    oids = _column_oids.get(sql)
    if oids is None:
        cur.execute(f"SELECT * FROM ({mogrified}) t LIMIT 0")
        oids = _column_oids[sql] = {c.name: c.type_code for c in cur.description}
    return oids


def fetch_all(conn, calls):
    """The rows of each (sql, params) in `calls`, as one round trip: a list of lists of dicts."""
    try:
        with conn.cursor() as cur:
            mogrified = [cur.mogrify(sql, params).decode() for sql, params in calls]
            oids = [_oids(cur, sql, m) for (sql, _), m in zip(calls, mogrified)]
            # The statement gets its own, shorter budget, so a timeout here still leaves the
            # one-by-one fallback inside the connection's statement_timeout. The last column puts
            # the connection's own timeout back for the rest of the request.
            cur.execute(f"SET LOCAL statement_timeout = {BATCH_TIMEOUT_MS}; SELECT " + ", ".join(
                f"COALESCE((SELECT json_agg(t) FROM ({m}) t), '[]'::json)::text" for m in mogrified)
                + ", set_config('statement_timeout',"
                  " (SELECT reset_val FROM pg_settings WHERE name = 'statement_timeout'), true)")
            texts = cur.fetchone()
    except Exception:
        conn.rollback()   # the pool is not autocommit: an error leaves the transaction aborted
        raise
    out = []
    for text, columns in zip(texts, oids):   # zip stops before the set_config column
        rows = json.loads(text, parse_float=Decimal)
        out.append([{k: _convert(v, columns.get(k)) for k, v in row.items()} for row in rows])
    return out


def _key(sql, params):
    return sql, repr(params)


def replaying(reads, batch):
    """The value of each `read(query)` in `reads`, with every query they issue answered by one
    `batch(calls)` round trip; None when batching can't be used (a read fails while its queries are
    recorded, or `batch` raises), so the caller runs them one by one as before.

    The queries are recorded with every read seeing no rows, so a read's later query that depends
    on what the first returned (history, then the term in progress) must also be listed as a read
    of its own. Replayed answers are looked up by SQL and parameters, so a query nobody recorded
    raises."""
    calls = {}
    for read in reads:
        def record(sql, params=None):
            calls[_key(sql, params)] = (sql, params)
            return []

        try:
            read(record)
        except Exception:
            log.warning("batched reads: a read failed while recording its queries; reading one by one", exc_info=True)
            return None
    ordered = list(calls.values())
    try:
        results = batch(ordered)
    except Exception:
        log.warning("batched reads failed; reading one by one", exc_info=True)
        return None
    answers = {_key(*call): rows for call, rows in zip(ordered, results)}

    def replay(sql, params=None):
        return answers[_key(sql, params)]

    return [read(replay) for read in reads]
