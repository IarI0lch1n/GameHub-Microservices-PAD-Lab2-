import json
import logging

from shared.config.settings import (
    settings,
)

from shared.tracing.observability import (
    get_tracing_client,
    is_infrastructure_path,
)


_logger = logging.getLogger(
    __name__
)


#
# These events remain available in Docker
# stdout, but are intentionally not mirrored
# into Langfuse.
#

SKIPPED_LOG_EVENTS = frozenset(
    {
        "logging_configured",

        "service_starting",
        "service_started",
        "service_stopping",
        "service_stopped",

        "tracing_configuration",

        "database_created",
        "database_initialized",

        "rabbitmq_connecting",
        "rabbitmq_connected",
        "rabbitmq_consumer_started",
        "rabbitmq_closed",

        "gateway_http_client_started",
        "gateway_http_client_stopped",

        "catalog_client_initialized",
        "catalog_client_closed",

        #
        # Request spans already contain
        # method/path/status/duration.
        #
        # Mirroring these again would only
        # duplicate information.
        #

        "request_started",
        "request_completed",
    }
)


def _langfuse_level(
    method_name: str,
    event_dict: dict,
) -> str:

    raw_level = str(
        event_dict.get(
            "level",
            method_name,
        )
    ).lower()

    if raw_level in {
        "critical",
        "exception",
        "error",
    }:

        return "ERROR"

    if raw_level in {
        "warning",
        "warn",
    }:

        return "WARNING"

    if raw_level == "debug":

        return "DEBUG"

    return "DEFAULT"


def _json_safe(
    value,
):

    return json.loads(
        json.dumps(
            value,
            ensure_ascii=False,
            default=str,
        )
    )


def mirror_log_to_langfuse(
    logger,
    method_name: str,
    event_dict: dict,
):

    #
    # Langfuse itself remains completely
    # optional for application runtime.
    #

    if not (
        settings.langfuse_enabled
        and settings
        .langfuse_log_events_enabled
    ):

        return event_dict

    event_name = str(
        event_dict.get(
            "event",
            "",
        )
    )

    if not event_name:

        return event_dict

    if (
        event_name
        in SKIPPED_LOG_EVENTS
    ):

        return event_dict

    path = event_dict.get(
        "path"
    )

    #
    # Docker health/readiness checks run
    # constantly and would otherwise flood
    # Langfuse.
    #

    if is_infrastructure_path(
        str(path)
        if path is not None
        else None
    ):

        return event_dict

    try:

        client = (
            get_tracing_client()
        )

        if client is None:

            return event_dict

        #
        # Only mirror log events when there
        # is already an active distributed
        # trace/span.
        #
        # This prevents startup/background
        # infrastructure logs from creating
        # random standalone traces.
        #

        trace_id = (
            client
            .get_current_trace_id()
        )

        observation_id = (
            client
            .get_current_observation_id()
        )

        if (
            not trace_id
            or not observation_id
        ):

            return event_dict

        metadata = {
            key: value
            for key, value
            in event_dict.items()
            if key
            not in {
                "event",
                "exc_info",
            }
        }

        level = _langfuse_level(
            method_name,
            event_dict,
        )

        status_message = None

        if level in {
            "WARNING",
            "ERROR",
        }:

            error = (
                event_dict.get(
                    "error"
                )
                or event_dict.get(
                    "status_message"
                )
            )

            if error is not None:

                status_message = str(
                    error
                )[:500]

        client.create_event(
            name=event_name,
            metadata=(
                _json_safe(
                    metadata
                )
            ),
            level=level,
            status_message=(
                status_message
            ),
        )

    except Exception:

        #
        # Logging/observability must never
        # break business functionality.
        #
        # Use stdlib logging here rather than
        # structlog to avoid processor
        # recursion.
        #

        _logger.exception(
            (
                "Unable to mirror "
                "application log "
                "event to Langfuse."
            )
        )

    return event_dict