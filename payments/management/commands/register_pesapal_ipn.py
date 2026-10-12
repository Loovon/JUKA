from urllib.parse import urlparse

from django.core.management.base import BaseCommand, CommandError

from payments.gateways.pesapal import PesaPalGateway


class Command(BaseCommand):
    help = 'Register a public HTTPS callback URL with PesaPal API 3.0.'

    def add_arguments(self, parser):
        parser.add_argument('--url', required=True, help='Public HTTPS PesaPal IPN callback URL.')

    def handle(self, *args, **options):
        callback_url = options['url'].strip()
        parsed_url = urlparse(callback_url)
        if parsed_url.scheme != 'https' or not parsed_url.netloc:
            raise CommandError('Provide a publicly reachable HTTPS callback URL.')

        try:
            ipn_id = PesaPalGateway().register_ipn_url(callback_url)
        except Exception as exc:
            raise CommandError('PesaPal IPN registration failed. Check configuration and callback reachability.') from exc

        self.stdout.write('IPN registration successful')
        self.stdout.write(f'IPN ID: {ipn_id}')
