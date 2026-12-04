"""Read-only client for the cage-tracking (refeeding) app.

fetch_cage_minutes_by_aisle() logs in with a Django session, pulls the cage
report and returns waiting cage minutes per aisle, e.g. {"8": 180, "12": 60}.

Config comes from environment variables (loaded from backend/.env if present):
    REFEEDING_BASE_URL   e.g. https://refeeding.rezteche.com
    REFEEDING_USERNAME
    REFEEDING_PASSWORD
"""
import logging
import os
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

# backend/.env (next to manage.py). Existing environment variables win over the file.
load_dotenv(Path(__file__).resolve().parent.parent / '.env')

TIMEOUT = 15  # seconds per request
MAX_PAGES = 50  # safety cap if the report is paginated
CACHE_SECONDS = 60  # one RF fetch serves every endpoint (cages, staffing, plan, forecasts, actuals)

_cache = {'at': 0.0, 'cages': None, 'running': None}
_cache_lock = threading.Lock()  # also guards _session (requests.Session isn't thread-safe)

# Logged-in RF session kept between fetches: log in once, re-login only when RF says
# the session expired (401/403) or the config changed.
_session = {'session': None, 'key': None}
# After a failed login (e.g. RF's 429 throttle) don't try again for this long; repeat the error.
LOGIN_BACKOFF_SECONDS = 60
_login_failure = {'at': 0.0, 'error': None}


class RefeedingError(Exception):
    """Raised when config is missing, login fails or the report can't be read."""


class RefeedingAuthError(RefeedingError):
    """RF refused the request as not logged in / not allowed (HTTP 401/403)."""


def _config():
    base = os.environ.get('REFEEDING_BASE_URL', '').strip().rstrip('/')
    user = os.environ.get('REFEEDING_USERNAME', '').strip()
    password = os.environ.get('REFEEDING_PASSWORD', '')
    missing = [name for name, value in [
        ('REFEEDING_BASE_URL', base), ('REFEEDING_USERNAME', user), ('REFEEDING_PASSWORD', password),
    ] if not value]
    if missing:
        raise RefeedingError(f"Missing setting(s): {', '.join(missing)}. Add them to backend/.env.")
    return base, user, password


def normalise_aisle(label):
    """'Aisle 8' / ' aisle 12 ' / '8' -> '8'. Returns '' if there's nothing usable."""
    if label is None:
        return ''
    text = re.sub(r'\baisle\b', '', str(label), flags=re.IGNORECASE)
    return text.strip().lower()


def _login(session, base, user, password):
    try:
        r = session.get(f'{base}/api/auth/csrf/', timeout=TIMEOUT)
        r.raise_for_status()
    except requests.RequestException as exc:
        raise RefeedingError(f'Could not reach {base} for the CSRF token: {exc}') from exc

    token = None
    try:
        body = r.json()
        if isinstance(body, dict):
            token = body.get('csrfToken') or body.get('csrftoken') or body.get('csrf_token')
    except ValueError:
        pass
    token = token or session.cookies.get('csrftoken')
    if not token:
        raise RefeedingError('Login failed: no CSRF token in the response body or cookies.')

    # Django's CSRF check on HTTPS also needs a same-origin Referer/Origin.
    headers = {'X-CSRFToken': token, 'Referer': f'{base}/', 'Origin': base}
    try:
        r = session.post(
            f'{base}/api/auth/login/',
            json={'username': user, 'password': password},
            headers=headers,
            timeout=TIMEOUT,
        )
    except requests.RequestException as exc:
        raise RefeedingError(f'Login request failed: {exc}') from exc
    if r.status_code in (400, 401, 403):
        raise RefeedingError(f'Login rejected (HTTP {r.status_code}): {r.text[:200]}')
    if not r.ok:
        raise RefeedingError(f'Login failed (HTTP {r.status_code}): {r.text[:200]}')


def _fetch_cages(session, base):
    """Return the list of cage dicts, following DRF-style pagination if present."""
    url, cages = f'{base}/api/report/cages/', []
    for _ in range(MAX_PAGES):
        try:
            r = session.get(url, timeout=TIMEOUT)
        except requests.RequestException as exc:
            raise RefeedingError(f'Cage report request failed: {exc}') from exc
        if r.status_code in (401, 403):
            raise RefeedingAuthError(f'Not allowed to read the cage report (HTTP {r.status_code}). Check the account.')
        if not r.ok:
            raise RefeedingError(f'Cage report failed (HTTP {r.status_code}): {r.text[:200]}')
        try:
            data = r.json()
        except ValueError as exc:
            raise RefeedingError('Cage report did not return JSON.') from exc

        if isinstance(data, list):
            return cages + data
        if isinstance(data, dict):
            page = data.get('results', data.get('cages'))
            if not isinstance(page, list):
                raise RefeedingError(f'Unexpected cage report shape (keys: {", ".join(data)[:200]}).')
            cages += page
            url = data.get('next')
            if not url:
                return cages
        else:
            raise RefeedingError('Unexpected cage report shape.')
    logger.warning('Cage report: stopped after %s pages', MAX_PAGES)
    return cages


def _fetch_running(session, base):
    """GET /api/graph/running/ -> list of {cage_id, aisle_label, running, ...}.

    Best effort: the running flags only decorate the plan, so any failure here is
    logged and returns None ("unknown") instead of failing the whole cage report.
    """
    try:
        r = session.get(f'{base}/api/graph/running/', timeout=TIMEOUT)
        r.raise_for_status()
        data = r.json()
    except (requests.RequestException, ValueError) as exc:
        logger.warning('Running cages unavailable: %s', exc)
        return None
    if isinstance(data, dict):  # tolerate a paginated / wrapped shape
        data = data.get('results', data.get('cages'))
    if not isinstance(data, list):
        logger.warning('Running cages: unexpected response shape')
        return None
    return data


def summarise_running(rows):
    """Count cages with running: true per aisle number, e.g. {"10": 1, "12": 1}."""
    counts = {}
    for row in rows or []:
        if not isinstance(row, dict) or row.get('running') is not True:
            continue
        aisle = normalise_aisle(row.get('aisle_label'))
        if aisle:
            counts[aisle] = counts.get(aisle, 0) + 1
    return counts


def running_cages(rows):
    """Cages with running: true, one dict each: {cage_id, code, aisle, staff_name}.

    staff_name is who RF says is running the cage; a missing, null or blank name
    (cage started without one) becomes None. Cages with no usable aisle are skipped,
    as summarise_running() does, so names and spin counts always agree.
    """
    result = []
    for row in rows or []:
        if not isinstance(row, dict) or row.get('running') is not True:
            continue
        aisle = normalise_aisle(row.get('aisle_label'))
        if not aisle:
            continue
        name = row.get('staff_name')
        name = name.strip() if isinstance(name, str) else None
        result.append({
            'cage_id': row.get('cage_id'),
            'code': row.get('code'),
            'aisle': aisle,
            'staff_name': name or None,
        })
    return result


def _drop_session():
    if _session['session'] is not None:
        _session['session'].close()
    _session.update(session=None, key=None)


def _logged_in_session(base, user, password):
    """The kept RF session, logging in only if there isn't one (or the config changed)."""
    key = (base, user, password)
    if _session['session'] is None or _session['key'] != key:
        _drop_session()
        failed = _login_failure['error']
        if failed is not None and time.monotonic() - _login_failure['at'] < LOGIN_BACKOFF_SECONDS:
            raise RefeedingError(f'{failed} (not retrying for {LOGIN_BACKOFF_SECONDS}s)')
        session = requests.Session()
        try:
            _login(session, base, user, password)
        except RefeedingError as exc:
            session.close()
            _login_failure.update(at=time.monotonic(), error=str(exc))
            raise
        except Exception:
            session.close()
            raise
        _login_failure.update(at=0.0, error=None)
        _session.update(session=session, key=key)
        logger.info('Logged in to the refeeding app')
    return _session['session']


def _get_feed():
    """Fetch the raw cage list plus the running list, reusing a successful result for
    CACHE_SECONDS, over a kept logged-in session.

    The refeeding app throttles logins (HTTP 429), so: one cached result serves every
    endpoint, and the session is reused across fetches. If RF answers 401/403 (session
    expired), log in once more and retry. Failures are never cached.
    """
    with _cache_lock:
        if _cache['cages'] is not None and time.monotonic() - _cache['at'] < CACHE_SECONDS:
            return _cache['cages'], _cache['running']
        base, user, password = _config()
        session = _logged_in_session(base, user, password)
        try:
            cages = _fetch_cages(session, base)
        except RefeedingAuthError:
            _drop_session()  # expired: one fresh login, one retry
            session = _logged_in_session(base, user, password)
            try:
                cages = _fetch_cages(session, base)
            except RefeedingAuthError:
                _drop_session()
                raise
        running = _fetch_running(session, base)  # same session; None if unavailable
        _cache.update(at=time.monotonic(), cages=cages, running=running)
        return cages, running


def _get_cages():
    return _get_feed()[0]


def fetch_cage_report():
    """The raw cage report (finished and unfinished cages). Raises RefeedingError on failure."""
    return _get_cages()


def fetch_running_cages():
    """running_cages() from the shared cached feed (no extra RF login).

    Returns None when RF's running list couldn't be read (unknown, not "nothing running").
    Raises RefeedingError if the feed itself is unavailable.
    """
    rows = _get_feed()[1]
    return None if rows is None else running_cages(rows)


def _parse_time(value):
    """ISO-8601 string ('2026-11-15T05:08:44Z') -> aware UTC datetime, or None."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _whole(value):
    return int(value) if float(value).is_integer() else value  # 180.0 -> 180


def summarise_cage_details(cages, now=None):
    """Unfinished cages only (end_at empty), grouped by aisle number.

    Returns {"8": {"minutes": 180, "cage_count": 3, "oldest_age_seconds": 5400}, ...}.
    oldest_age_seconds = now - earliest created_at in that aisle (None if no usable created_at).
    """
    now = now or datetime.now(timezone.utc)
    totals, skipped = {}, 0
    for cage in cages:
        if not isinstance(cage, dict) or cage.get('end_at'):
            continue  # finished (or not a cage record)
        aisle = normalise_aisle(cage.get('aisle_label'))
        try:
            minutes = float(cage.get('planned_minutes'))
        except (TypeError, ValueError):
            minutes = None
        if not aisle or minutes is None:
            skipped += 1
            continue
        entry = totals.setdefault(aisle, {'minutes': 0, 'cage_count': 0, 'oldest': None})
        entry['minutes'] += minutes
        entry['cage_count'] += 1
        created = _parse_time(cage.get('created_at'))
        if created and (entry['oldest'] is None or created < entry['oldest']):
            entry['oldest'] = created
    if skipped:
        logger.warning('Cage report: skipped %s unfinished cage(s) with no aisle or planned_minutes', skipped)
    return {
        aisle: {
            'minutes': _whole(e['minutes']),
            'cage_count': e['cage_count'],
            'oldest_age_seconds': max(0, int((now - e['oldest']).total_seconds())) if e['oldest'] else None,
        }
        for aisle, e in totals.items()
    }


def summarise_cages(cages):
    """Unfinished cages only (end_at empty), summed planned_minutes per aisle number."""
    return {aisle: e['minutes'] for aisle, e in summarise_cage_details(cages).items()}


def fetch_cage_details_by_aisle(raise_errors=True):
    """Like fetch_cage_minutes_by_aisle(), but each aisle maps to
    {"minutes", "cage_count", "oldest_age_seconds", "running"}.

    running = cages in that aisle RF currently marks running (0 if none, or if RF's
    running list couldn't be read).

    raise_errors=False -> logs the reason and returns None (so callers can tell
    "feeding app unreachable" apart from "no unfinished cages" = {}).
    """
    try:
        cages, running_rows = _get_feed()
        details = summarise_cage_details(cages)
        running = summarise_running(running_rows)
        for aisle, entry in details.items():
            entry['running'] = running.get(aisle, 0)
        return details
    except RefeedingError as exc:
        if raise_errors:
            raise
        logger.error('Refeeding fetch failed: %s', exc)
        return None


def fetch_cage_minutes_by_aisle(raise_errors=True):
    """Return {"aisle number": total waiting cage minutes}.

    raise_errors=True  -> raises RefeedingError with a clear message on any failure.
    raise_errors=False -> logs the reason and returns {} (safe to call from a view).
    """
    try:
        return summarise_cages(_get_cages())
    except RefeedingError as exc:
        if raise_errors:
            raise
        logger.error('Refeeding fetch failed: %s', exc)
        return {}
