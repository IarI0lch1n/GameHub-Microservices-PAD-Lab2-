import logging
import sys

import structlog

from shared.config.settings import (
    settings,
)

from shared.logging.langfuse import (
    mirror_log_to_langfuse,
)


def configure_logging(
    service_name: str,
) -> None:
    """
    Configure structured JSON logging
    for a GameHub microservice.

    Selected business events are also
    mirrored into the currently active
    Langfuse trace.
    """

    level = getattr(
        logging,
        settings.log_level.upper(),
        logging.INFO,
    )

    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=level,
        force=True,
    )

    structlog.configure(
        processors=[
            #
            # Add request/service context
            # stored in structlog contextvars.
            #
            structlog.contextvars.merge_contextvars,

            #
            # Add standard logging level.
            #
            structlog.stdlib.add_log_level,

            #
            # Add UTC timestamp.
            #
            structlog.processors.TimeStamper(
                fmt="iso",
                utc=True,
                key="timestamp",
            ),

            #
            # Mirror selected structured
            # application/business events
            # into the active Langfuse trace.
            #
            # Health checks, lifecycle events,
            # request_started/request_completed
            # and other infrastructure noise
            # are filtered inside this
            # processor.
            #
            mirror_log_to_langfuse,

            #
            # Rename structlog's "event"
            # field into our JSON "message"
            # field.
            #
            structlog.processors.EventRenamer(
                "message"
            ),

            #
            # Final Docker/stdout JSON output.
            #
            structlog.processors.JSONRenderer(),
        ],

        wrapper_class=(
            structlog
            .make_filtering_bound_logger(
                level
            )
        ),

        logger_factory=(
            structlog
            .stdlib
            .LoggerFactory()
        ),

        cache_logger_on_first_use=True,
    )

    logger = get_logger(
        service_name
    )

    logger.info(
        "logging_configured",
        environment=(
            settings.app_env
        ),
        log_level=(
            settings.log_level
        ),
    )


def get_logger(
    service_name: str,
):
    """
    Return a structured logger permanently
    bound to the current service name.
    """

    return (
        structlog
        .get_logger()
        .bind(
            service=service_name
        )
    )