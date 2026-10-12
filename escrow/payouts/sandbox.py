import hashlib

from .base import PayoutGateway


class SandboxPayoutGateway(PayoutGateway):
    def release(self, escrow, idempotency_key):
        digest = hashlib.sha256(idempotency_key.encode('utf-8')).hexdigest()[:24]
        return {'reference': f'sandbox-{digest}', 'status': 'accepted'}
