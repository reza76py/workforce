"""In-app scheduler for the daily cage-finish forecast and actual capture.

Jobs (Australia/Brisbane time):
    06:00 daily               -> build_forecasts(today)
    07:00 to 20:00, hourly    -> capture_actuals(today)

Started once from CoreConfig.ready() (see should_start()); turn off with ENABLE_SCHEDULER=false.
Each job logs its result and swallows errors, so RF being down or throttled never stops the
scheduler. `python manage.py run_scheduled_now` runs the same job functions on demand.
"""
import datetime
import logging
import os
import sys
import threading

from django.conf import settings
from django.db import close_old_connections

from .planning import LOCAL_TZ, build_forecasts, capture_actuals

logger = logging.getLogger(__name__)

FORECAST_TIME = (6, 0)  # hour, minute
ACTUALS_HOURS = '7-20'  # cron hour field: on the hour, 07:00 through 20:00
SERVERS = ('gunicorn', 'uvicorn', 'daphne', 'hypercorn', 'waitress')  # production entry points

_scheduler = None
_start_lock = threading.Lock()


def local_today():
    """Today's date in the store's timezone (not the server's)."""
    return datetime.datetime.now(LOCAL_TZ).date()


def _summary(result):
    """One line per run: status, saved, and a short per-department breakdown."""
    parts = [f"status={result['status']}", f"saved={result['saved']}"]
    if result.get('message'):
        parts.append(f"message={result['message']!r}")
    for d in result.get('departments', []):
        if 'actual_finish' in d:
            gap = d['gap_minutes']
            gap_text = '' if gap is None else f' gap {gap:+d}m'
            parts.append(f"{d['department']}: actual {d['actual_finish']} (forecast {d['forecast_finish'] or '-'}){gap_text}")
        else:
            parts.append(f"{d['department']}: forecast {d['forecast_finish'] or '-'} "
                         f"({d['cage_minutes']} min, {d['people_assigned']} ppl)")
    return '; '.join(parts)


def _run(name, func, date=None):
    """Run one job safely: log start + result, never raise. Returns the result (or None on error)."""
    date = date or local_today()
    # In the scheduler's worker thread, drop stale DB connections before and after (like a
    # request would). Not when called directly (run_scheduled_now), where the caller owns it.
    in_worker = threading.current_thread() is not threading.main_thread()
    if in_worker:
        close_old_connections()
    logger.info('Scheduled job %s starting for %s', name, date)
    try:
        result = func(date)
    except Exception:  # anything unexpected: log it, keep the scheduler alive
        logger.exception('Scheduled job %s failed for %s', name, date)
        return None
    finally:
        if in_worker:
            close_old_connections()
    level = logging.INFO if result.get('status') == 'ok' else logging.WARNING
    logger.log(level, 'Scheduled job %s done for %s: %s', name, date, _summary(result))
    return result


def job_build_forecast(date=None):
    return _run('build_forecast', build_forecasts, date)


def job_capture_actuals(date=None):
    return _run('capture_actuals', capture_actuals, date)


JOBS = {'forecast': job_build_forecast, 'actuals': job_capture_actuals}


def should_start(argv=None, environ=None):
    """Start only in the one process that serves requests.

    - Disabled by settings.ENABLE_SCHEDULER = False.
    - `manage.py runserver`: only in the auto-reloader's child (RUN_MAIN == 'true'),
      or with --noreload (no child process then). Never in the reloader's watcher process.
    - Any other management command (migrate, shell, test, actuals, ...): never.
    - A known WSGI/ASGI server (gunicorn, uvicorn, ...): start. Assumes ONE worker process;
      with several workers each would run the jobs (harmless, as they upsert, but wasteful).
    - Anything else (scripts, pytest, notebooks that import Django): never.
    """
    argv = sys.argv if argv is None else argv
    environ = os.environ if environ is None else environ
    if not getattr(settings, 'ENABLE_SCHEDULER', True) or not argv:
        return False
    program = os.path.basename(argv[0]).lower()
    if program == 'manage.py':
        if argv[1:2] != ['runserver']:
            return False
        return environ.get('RUN_MAIN') == 'true' or '--noreload' in argv
    return any(server in program for server in SERVERS)


def start():
    """Create and start the BackgroundScheduler once per process. Safe to call twice."""
    global _scheduler
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger

    with _start_lock:
        if _scheduler is not None:
            return _scheduler
        scheduler = BackgroundScheduler(
            timezone=LOCAL_TZ,
            # One run at a time per job; if the process was busy/asleep at fire time,
            # still run once if within 15 minutes, never stack up missed runs.
            job_defaults={'coalesce': True, 'max_instances': 1, 'misfire_grace_time': 15 * 60},
        )
        hour, minute = FORECAST_TIME
        scheduler.add_job(job_build_forecast, CronTrigger(hour=hour, minute=minute, timezone=LOCAL_TZ),
                          id='build_forecast', name='Build forecast (06:00 daily)')
        scheduler.add_job(job_capture_actuals, CronTrigger(hour=ACTUALS_HOURS, minute=0, timezone=LOCAL_TZ),
                          id='capture_actuals', name='Capture actuals (hourly 07:00-20:00)')
        scheduler.start()
        _scheduler = scheduler
        for job in scheduler.get_jobs():
            logger.info('Scheduler: %s, next run %s', job.name, job.next_run_time.isoformat())
        return scheduler
