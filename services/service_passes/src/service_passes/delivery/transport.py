import json
import os
from hashlib import sha256
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

from cryptography.hazmat.primitives.serialization import load_pem_private_key
from django.conf import settings

from service_passes.credentials import issue_delivery

from .catalogue import validate


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def send(delivery):
    raw = bytes(delivery.event.message)
    if sha256(raw).hexdigest() != delivery.event.digest:
        raise ValueError("Event bytes changed")
    message = json.loads(raw)
    kind, targets = validate(message)
    stream = delivery.stream
    if (
        stream.publisher != settings.SERVICE_NAME
        or message["sourceService"] != stream.publisher
        or stream.consumer not in targets
        or stream.aggregate_type != kind
        or str(stream.aggregate_id) != message["aggregateId"]
        or delivery.event.revision != message["aggregateVersion"]
        or str(delivery.event_id) != message["eventId"]
    ):
        raise ValueError("Invalid delivery")
    if (
        delivery.sequence > 1
        and not stream.delivery_set.filter(
            sequence=delivery.sequence - 1, job__status="done"
        ).exists()
    ):
        raise ValueError("Missing predecessor")
    key = load_pem_private_key(
        Path(os.environ["SERVICE_PASS_PRIVATE_KEY_FILE"]).read_bytes(), password=None
    )
    token = issue_delivery(
        key,
        stream.consumer,
        delivery.event_id,
        message["eventType"],
        delivery.sequence,
        raw,
    )
    request = Request(
        f"http://{stream.consumer}:8000/internal/v1/events/",
        data=raw,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "X-Delivery-Sequence": str(delivery.sequence),
        },
    )
    with build_opener(NoRedirect()).open(request, timeout=10) as response:
        result = json.loads(response.read(1024))
        if response.status != 200 or result != {
            "status": "accepted",
            "eventId": str(delivery.event_id),
            "sequence": delivery.sequence,
        }:
            raise ValueError("Invalid acknowledgement")
