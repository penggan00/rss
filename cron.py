#!/usr/bin/env python3
# ~/rss/cron.py
# crontab:
# (crontab -l 2>/dev/null | grep -v 'cron\.py\|cron\.sh'; echo "* * * * * /usr/bin/python3 $HOME/rss/cron.py") | crontab -

import os
import subprocess
import socket
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg2

BASE_DIR = Path.home() / "rss"

RUNNER = socket.gethostname()
TZ = ZoneInfo("Asia/Shanghai")

# ========== 任务配置 ==========
JOBS = [
    {
        "name": "usd",
        "script": BASE_DIR / "usd.sh",
        "interval": None,
        "times": ["06:10", "16:10", "23:10"],
        "dows": [1, 2, 3, 4, 5],
        "enabled": True,
    },
    {
        "name": "usd_weekend",
        "script": BASE_DIR / "usd.sh",
        "interval": None,
        "times": ["06:10"],
        "dows": [6, 7],
        "enabled": True,
    },
    {
        "name": "rss",
        "script": BASE_DIR / "rss.sh",
        "interval": 300,
        "times": None,
        "dows": None,
        "enabled": False,
    },
    {
        "name": "mail",
        "script": BASE_DIR / "mail.sh",
        "interval": 300,
        "times": None,
        "dows": None,
        "enabled": False,
    },
]


def load_pg_url() -> str:
    env_file = BASE_DIR / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("PG_URL="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    url = os.environ.get("PG_URL")
    if not url:
        raise RuntimeError("未找到 PG_URL")
    return url


PG_URL = load_pg_url()


def get_conn():
    return psycopg2.connect(PG_URL, connect_timeout=10)


def init_db(conn):
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS cron_state (
                job_name VARCHAR(64) PRIMARY KEY,
                last_run TIMESTAMPTZ NOT NULL DEFAULT '1970-01-01 00:00:00+00',
                runner   VARCHAR(64)
            );
        """)
        for job in JOBS:
            cur.execute("""
                INSERT INTO cron_state (job_name) VALUES (%s)
                ON CONFLICT (job_name) DO NOTHING;
            """, (job["name"],))
    conn.commit()


def claim_job(conn, name: str, interval_sec: int) -> bool:
    with conn.cursor() as cur:
        cur.execute("""
            UPDATE cron_state
            SET last_run = NOW(), runner = %s
            WHERE job_name = %s
              AND last_run <= NOW() - (%s || ' seconds')::interval
            RETURNING 1
        """, (RUNNER, name, interval_sec))
        got = cur.fetchone() is not None
    conn.commit()
    return got


def run_job(job):
    subprocess.Popen(
        ["/bin/bash", str(job["script"])],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def should_run(job, now_local: datetime) -> bool:
    if not job.get("enabled", True):
        return False
    dows = job.get("dows")
    if dows is not None and now_local.isoweekday() not in dows:
        return False
    if job.get("times"):
        return now_local.strftime("%H:%M") in job["times"]
    if job.get("interval"):
        return True
    return False


def main():
    try:
        conn = get_conn()
        init_db(conn)
    except Exception:
        return

    now_local = datetime.now(TZ)

    for job in JOBS:
        if not should_run(job, now_local):
            continue
        interval = job.get("interval") or 300
        try:
            got = claim_job(conn, job["name"], interval)
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            continue
        if got:
            run_job(job)

    conn.close()


if __name__ == "__main__":
    main()