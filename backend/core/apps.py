import logging

from django.apps import AppConfig

logger = logging.getLogger(__name__)


class CoreConfig(AppConfig):
    name = 'core'

    def ready(self):
        # Daily forecast + hourly actual capture. Started once, only in the serving
        # process (see core.scheduler.should_start), and never during other commands/tests.
        from . import scheduler

        if scheduler.should_start():
            try:
                scheduler.start()
            except Exception:  # a scheduler problem must never stop the API from booting
                logger.exception('Scheduler failed to start; forecasts/actuals must be run manually')
