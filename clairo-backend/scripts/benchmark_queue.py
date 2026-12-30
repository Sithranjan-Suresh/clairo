"""How much faster do more workers drain the job queue, and is any job run twice?

    DATABASE_URL=postgresql://... python scripts/benchmark_queue.py

Use an empty throwaway PostgreSQL database: this deletes the jobs in it. Each
worker is its own process running the real worker code. The job itself is a
stand-in that sleeps for half a second, about as long as an AI call waits.
"""
import multiprocessing
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("GROQ_API_KEY", "benchmark")
os.environ.setdefault("LOG_LEVEL", "ERROR")

JOBS = 200
JOB_SECONDS = 0.5


def work(ready, go):
    from app.jobs import worker

    def stand_in(db, job):
        time.sleep(JOB_SECONDS)
        return {"worker": os.getpid()}

    worker.HANDLERS["benchmark"] = stand_in
    ready.release()
    go.wait()
    while worker.process_one():
        pass


def run(workers):
    from sqlalchemy import delete, select

    from app.database import SessionLocal, engine
    from app.models import Job
    from app.repositories import jobs

    with SessionLocal() as db:
        db.execute(delete(Job))
        for _ in range(JOBS):
            jobs.enqueue(db, "benchmark")
        db.commit()
    engine.dispose()

    ctx = multiprocessing.get_context("spawn")
    ready, go = ctx.Semaphore(0), ctx.Event()
    processes = [ctx.Process(target=work, args=(ready, go)) for _ in range(workers)]
    for p in processes:
        p.start()
    for _ in processes:
        ready.acquire()
    start = time.perf_counter()
    go.set()
    for p in processes:
        p.join()
    seconds = time.perf_counter() - start

    with SessionLocal() as db:
        done = db.scalars(select(Job)).all()
        succeeded = sum(j.status == "succeeded" for j in done)
        repeated = sum(j.attempts != 1 for j in done)
    engine.dispose()
    return seconds, succeeded, repeated


def main():
    from app.config import IS_POSTGRES
    from app.migrations import run_migrations

    if not IS_POSTGRES:
        sys.exit("Set DATABASE_URL to a PostgreSQL database first.")
    run_migrations()
    base = None
    for workers in (1, 2, 4, 8):
        seconds, succeeded, repeated = run(workers)
        base = base or seconds
        print(f"{workers} workers: {seconds:6.1f} s, {60 * JOBS / seconds:5.0f} jobs a minute, "
              f"{base / seconds:.1f}x, {succeeded} of {JOBS} succeeded, {repeated} run twice")


if __name__ == "__main__":
    main()
