import asyncio
import os
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool


pytestmark = pytest.mark.skipif(
    not os.getenv("DATABASE_URL"), reason="Set DATABASE_URL to a migrated disposable PostgreSQL database"
)


async def seed(connection):
    ids = {name: uuid4() for name in ("user", "subject", "other", "consent", "scan", "record", "evidence", "report", "other_report")}
    await connection.exec_driver_sql(
        "INSERT INTO users (id,email_normalized) VALUES ($1,'test@example.invalid')", (ids["user"],)
    )
    await connection.exec_driver_sql(
        "INSERT INTO subjects (id,owner_id,full_name,email_normalized,is_demo) "
        "VALUES ($1,$3,'Subjek Demo','demo@example.invalid',true), ($2,$3,'Subjek Lain','other@example.invalid',true)",
        (ids["subject"], ids["other"], ids["user"]),
    )
    await connection.exec_driver_sql(
        "INSERT INTO consent_events (id,subject_id,notice_version,scope,granted_at) VALUES ($1,$2,'v1','public_profiles',now())",
        (ids["consent"], ids["subject"]),
    )
    await connection.exec_driver_sql(
        "INSERT INTO scan_runs (id,subject_id,consent_id) VALUES ($1,$2,$3)",
        (ids["scan"], ids["subject"], ids["consent"]),
    )
    pending = await connection.exec_driver_sql(
        "INSERT INTO osint_records (id,subject_id,scan_id,platform_key,identifier,profile_url) "
        "VALUES ($1,$2,$3,'github','sample','https://github.com/sample') RETURNING status",
        (ids["record"], ids["subject"], ids["scan"]),
    )
    assert pending.scalar_one() == "PENDING"
    confirmed = await connection.exec_driver_sql(
        "UPDATE osint_records SET status='CONFIRMED',reviewed_by=$1,reviewed_at=now() WHERE id=$2 RETURNING status",
        (ids["user"], ids["record"]),
    )
    assert confirmed.scalar_one() == "CONFIRMED"
    await connection.exec_driver_sql(
        "INSERT INTO record_evidence (id,record_id,subject_id,evidence_type,source_url,observed_at,data) "
        "VALUES ($1,$2,$3,'bio','https://github.com/sample',now(),'{\"text\":\"Desain\"}')",
        (ids["evidence"], ids["record"], ids["subject"]),
    )
    await connection.exec_driver_sql("INSERT INTO keyword_rule_sets (version,label) VALUES (1001,'Demo v1'), (1002,'Demo v2')")
    await connection.exec_driver_sql(
        "INSERT INTO keyword_rules (rule_set_version,term_normalized,topic,weight) "
        "VALUES (1001,'desain','Desain',1.25), (1002,'desain','Desain',2.5)"
    )
    await connection.exec_driver_sql(
        "INSERT INTO reports (id,subject_id,rule_set_version,method_version,timezone) "
        "VALUES ($1,$2,1001,'demo','Asia/Jakarta'), ($3,$4,1001,'demo','Asia/Jakarta')",
        (ids["report"], ids["subject"], ids["other_report"], ids["other"]),
    )
    await connection.exec_driver_sql(
        "INSERT INTO report_fields (report_id,field_key,subject_id,value) VALUES "
        "($1,'interests',$2,'[\"Desain\"]'), ($3,'interests',$4,'[]')",
        (ids["report"], ids["subject"], ids["other_report"], ids["other"]),
    )
    return ids


async def assert_rejected(connection, constraint, sql, parameters=()):
    with pytest.raises(IntegrityError, match=constraint):
        async with connection.begin_nested():
            await connection.exec_driver_sql(sql, parameters)


def test_postgres_constraints_and_provenance():
    async def verify():
        engine = create_async_engine(os.environ["DATABASE_URL"], poolclass=NullPool)
        try:
            async with engine.connect() as connection:
                transaction = await connection.begin()
                try:
                    ids = await seed(connection)
                    await assert_rejected(
                        connection, "fk_scan_consent_subject",
                        "INSERT INTO scan_runs (id,subject_id,consent_id) VALUES ($1,$2,$3)",
                        (uuid4(), ids["other"], ids["consent"]),
                    )
                    await assert_rejected(
                        connection, "ck_record_review",
                        "UPDATE osint_records SET status='REJECTED',reviewed_by=NULL WHERE id=$1", (ids["record"],),
                    )
                    await assert_rejected(
                        connection, "ck_record_similarity",
                        "UPDATE osint_records SET handle_similarity=1.01 WHERE id=$1", (ids["record"],),
                    )
                    cache_insert = (
                        "INSERT INTO probe_cache (platform_key,probe_key_sha256,outcome,probed_at,expires_at) "
                        "VALUES ('github',$1,'FOUND',now(),now() + $2::text::interval)"
                    )
                    await connection.exec_driver_sql(cache_insert, ("a" * 64, "24 hours"))
                    await assert_rejected(connection, "ck_cache_ttl", cache_insert, ("b" * 64, "23 hours"))
                    await assert_rejected(
                        connection, "ck_keyword_weight",
                        "INSERT INTO keyword_rules (rule_set_version,term_normalized,topic,weight) VALUES (1001,'kopi','Kopi',0)",
                    )
                    insert_source = (
                        "INSERT INTO report_field_sources (report_id,field_key,evidence_id,subject_id,contribution) "
                        "VALUES ($1,'interests',$2,$3,'keyword: desain')"
                    )
                    await connection.exec_driver_sql(insert_source, (ids["report"], ids["evidence"], ids["subject"]))
                    await assert_rejected(connection, "fk_source_evidence_subject", insert_source,
                                          (ids["other_report"], ids["evidence"], ids["other"]))
                    result = await connection.exec_driver_sql(
                        "SELECT source_url FROM report_field_sources JOIN record_evidence ON evidence_id = record_evidence.id"
                    )
                    assert result.scalar_one() == "https://github.com/sample"
                finally:
                    await transaction.rollback()
        finally:
            await engine.dispose()

    asyncio.run(verify())
