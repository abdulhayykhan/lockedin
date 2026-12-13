"""Web Push with VAPID, implemented on the cryptography library.

Push is off until an operator generates a VAPID key pair and sets
``VAPID_PUBLIC_KEY`` / ``VAPID_PRIVATE_KEY`` / ``VAPID_SUBJECT`` in the
deployment environment (generation and provisioning steps live in
docs/ADMIN-AND-SAFETY.md). Nothing here fakes delivery: without keys the
API reports push as not configured and the preference center keeps
working over in-app and email channels.

Payload encryption follows RFC 8291 (aes128gcm) and the VAPID
authorization header follows RFC 8292 (ES256 JWT). Subscription endpoints
are restricted to known push-service hosts so a stored subscription can
never turn the server into an SSRF client.
"""

import base64
import json
import os
import time
from typing import Any, Optional
from urllib.parse import urlparse

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import get_settings

# Hosts of the browser push services. Suffix match on a label boundary.
ALLOWED_PUSH_HOSTS = (
    "fcm.googleapis.com",
    "updates.push.services.mozilla.com",
    "push.services.mozilla.com",
    "web.push.apple.com",
    "notify.windows.com",
)


def _b64url_decode(value: str) -> bytes:
    padded = value.strip() + "=" * (-len(value.strip()) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def vapid_config() -> Optional[dict[str, str]]:
    settings = get_settings()
    public = os.environ.get("VAPID_PUBLIC_KEY") or settings.vapid_public_key
    private = os.environ.get("VAPID_PRIVATE_KEY") or settings.vapid_private_key
    subject = os.environ.get("VAPID_SUBJECT") or settings.vapid_subject
    if not public or not private or not subject:
        return None
    return {"publicKey": public.strip(), "privateKey": private.strip(), "subject": subject.strip()}


def push_configured() -> bool:
    return vapid_config() is not None


def generate_vapid_keypair() -> dict[str, str]:
    """Generate a fresh VAPID key pair (operator provisioning helper)."""
    private = ec.generate_private_key(ec.SECP256R1())
    private_bytes = private.private_numbers().private_value.to_bytes(32, "big")
    public_bytes = private.public_key().public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    return {
        "publicKey": _b64url_encode(public_bytes),
        "privateKey": _b64url_encode(private_bytes),
    }


def validate_subscription(subscription: dict[str, Any]) -> dict[str, Any]:
    """Validate a browser PushSubscription; raise ValueError when unsafe."""
    endpoint = str(subscription.get("endpoint") or "").strip()
    parsed = urlparse(endpoint)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Push endpoint must be an https URL.")
    host = parsed.hostname.lower()
    if not any(host == allowed or host.endswith("." + allowed) for allowed in ALLOWED_PUSH_HOSTS):
        raise ValueError("Push endpoint host is not a known push service.")
    keys = subscription.get("keys") or {}
    try:
        p256dh = _b64url_decode(str(keys.get("p256dh") or ""))
        auth = _b64url_decode(str(keys.get("auth") or ""))
    except Exception as exc:  # noqa: BLE001
        raise ValueError("Push subscription keys are invalid.") from exc
    if len(p256dh) != 65 or p256dh[0] != 0x04:
        raise ValueError("Push subscription p256dh key is invalid.")
    if len(auth) < 16:
        raise ValueError("Push subscription auth secret is invalid.")
    # Confirm the point is on the curve.
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), p256dh)
    return {
        "endpoint": endpoint,
        "keys": {"p256dh": str(keys["p256dh"]), "auth": str(keys["auth"])},
    }


def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


def encrypt_payload(subscription: dict[str, Any], payload: bytes) -> bytes:
    """RFC 8291 aes128gcm encryption for one subscription."""
    receiver_public_bytes = _b64url_decode(subscription["keys"]["p256dh"])
    auth_secret = _b64url_decode(subscription["keys"]["auth"])
    receiver_public = ec.EllipticCurvePublicKey.from_encoded_point(
        ec.SECP256R1(), receiver_public_bytes
    )
    sender_private = ec.generate_private_key(ec.SECP256R1())
    sender_public_bytes = sender_private.public_key().public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    shared = sender_private.exchange(ec.ECDH(), receiver_public)
    salt = os.urandom(16)
    key_info = b"WebPush: info\x00" + receiver_public_bytes + sender_public_bytes
    ikm = _hkdf(auth_secret, shared, key_info, 32)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    ciphertext = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    # Record size 4096 covers our small payloads in a single record.
    header = salt + (4096).to_bytes(4, "big") + bytes([len(sender_public_bytes)])
    return header + sender_public_bytes + ciphertext


def vapid_authorization(endpoint: str, config: dict[str, str]) -> str:
    """RFC 8292 VAPID Authorization header value for one push endpoint."""
    parsed = urlparse(endpoint)
    audience = f"{parsed.scheme}://{parsed.netloc}"
    header = {"typ": "JWT", "alg": "ES256"}
    claims = {
        "aud": audience,
        "exp": int(time.time()) + 12 * 3600,
        "sub": config["subject"],
    }
    signing_input = (
        _b64url_encode(json.dumps(header, separators=(",", ":")).encode())
        + "."
        + _b64url_encode(json.dumps(claims, separators=(",", ":")).encode())
    ).encode("ascii")
    private_value = int.from_bytes(_b64url_decode(config["privateKey"]), "big")
    private_key = ec.derive_private_key(private_value, ec.SECP256R1())
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    der = private_key.sign(signing_input, ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    token = signing_input.decode("ascii") + "." + _b64url_encode(signature)
    return f"vapid t={token}, k={config['publicKey']}"


def send_push(
    subscription: dict[str, Any],
    payload: dict[str, Any],
    *,
    client: Optional[Any] = None,
) -> int:
    """Deliver one push; returns the push service HTTP status.

    404/410 mean the subscription is gone and the caller should delete it.
    """
    config = vapid_config()
    if config is None:
        raise RuntimeError("Web Push is not configured (VAPID keys are not set).")
    clean = validate_subscription(subscription)
    body = encrypt_payload(clean, json.dumps(payload).encode("utf-8"))
    headers = {
        "Authorization": vapid_authorization(clean["endpoint"], config),
        "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream",
        "TTL": "86400",
        "Urgency": "normal",
    }
    if client is not None:
        response = client.post(clean["endpoint"], content=body, headers=headers)
        return int(response.status_code)
    with httpx.Client(timeout=15) as http:
        response = http.post(clean["endpoint"], content=body, headers=headers)
        return int(response.status_code)
