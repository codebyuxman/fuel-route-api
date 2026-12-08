import logging

logger = logging.getLogger(__name__)


def warm_up() -> None:
    """Load in-memory data once at startup. Failures are logged, never fatal."""
    try:
        from routing.services.geocoding import _gazetteer
        from routing.services.stations import get_index

        _gazetteer()
        logger.info("Loaded %d fuel stations into memory.", len(get_index()))
    except Exception:  # e.g. migrations not run yet
        logger.exception("Warm-up skipped")
