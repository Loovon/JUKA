from abc import ABC, abstractmethod


class PayoutGateway(ABC):
    @abstractmethod
    def release(self, escrow, idempotency_key):
        raise NotImplementedError
