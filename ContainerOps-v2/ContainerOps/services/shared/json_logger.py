"""
Structured JSON logger with automatic OpenTelemetry trace_id and span_id injection.

Why JSON logging?
Fluent Bit tails /var/log/containers/*.log and parses each JSON line natively without
fragile regex patterns. Embedding trace_id and span_id in every log record enables
one-click Log <-> Trace correlation between Grafana Loki and Grafana Tempo.
"""

import json
import logging
import os
import sys
from datetime import datetime, timezone
from opentelemetry import trace


class OTelJsonFormatter(logging.Formatter):
    def __init__(self, service_name: str):
        super().__init__()
        self.service_name = service_name
        self.pod_name = os.getenv("POD_NAME", os.getenv("HOSTNAME", "local"))
        self.namespace = os.getenv("POD_NAMESPACE", "containerops")

    def format(self, record: logging.LogRecord) -> str:
        span = trace.get_current_span()
        span_ctx = span.get_span_context() if span else None

        trace_id = (
            format(span_ctx.trace_id, "032x")
            if span_ctx and span_ctx.is_valid
            else "0" * 32
        )
        span_id = (
            format(span_ctx.span_id, "016x")
            if span_ctx and span_ctx.is_valid
            else "0" * 16
        )

        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "service": self.service_name,
            "pod": self.pod_name,
            "namespace": self.namespace,
            "logger": record.name,
            "message": record.getMessage(),
            "trace_id": trace_id,
            "span_id": span_id,
        }

        # Attach structured extra fields passed via logger.info("msg", extra={...})
        for key in (
            "method",
            "path",
            "status_code",
            "duration_ms",
            "order_id",
            "item_id",
            "quantity",
            "error_type",
            "downstream",
        ):
            if hasattr(record, key):
                payload[key] = getattr(record, key)

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, default=str)


def get_logger(service_name: str) -> logging.Logger:
    logger = logging.getLogger(service_name)
    if logger.handlers:
        return logger

    log_level = os.getenv("LOG_LEVEL", "INFO").upper()
    logger.setLevel(getattr(logging, log_level, logging.INFO))

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(OTelJsonFormatter(service_name))
    logger.addHandler(handler)
    logger.propagate = False
    return logger
