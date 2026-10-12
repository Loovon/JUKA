from abc import ABC, abstractmethod


class PaymentGateway(ABC):
    @abstractmethod
    def initialize_payment(self, payment, redirect_url):
        raise NotImplementedError

    @abstractmethod
    def verify_transaction(self, transaction_id):
        raise NotImplementedError
