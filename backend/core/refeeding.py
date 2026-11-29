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
from pathlib import Path

import requests
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

# backend/.env (next to manage.py). Existing environment variables win over the file.
load_dotenv(Path(__file__).resolve().parent.parent / '.env')

TIMEOUT = 15  # seconds per request
MAX_PAGES = 50  # safety cap if the report is paginated


class RefeedingError(Exception):
    """Raised when config is missing, login fails or the report can't be read."""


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
            raise RefeedingError(f'Not allowed to read the cage report (HTTP {r.status_code}). Check the account.')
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


def summarise_cages(cages):
    """Unfinished cages only (end_at empty), summed planned_minutes per aisle number."""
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
        totals[aisle] = totals.get(aisle, 0) + minutes
    if skipped:
        logger.warning('Cage report: skipped %s unfinished cage(s) with no aisle or planned_minutes', skipped)
    # whole numbers stay ints: {"8": 180}
    return {k: int(v) if float(v).is_integer() else v for k, v in totals.items()}


def fetch_cage_minutes_by_aisle(raise_errors=True):
    """Return {"aisle number": total waiting cage minutes}.

    raise_errors=True  -> raises RefeedingError with a clear message on any failure.
    raise_errors=False -> logs the reason and returns {} (safe to call from a view).
    """
    try:
        base, user, password = _config()
        with requests.Session() as session:
            _login(session, base, user, password)
            return summarise_cages(_fetch_cages(session, base))
    except RefeedingError as exc:
        if raise_errors:
            raise
        logger.error('Refeeding fetch failed: %s', exc)
        return {}
