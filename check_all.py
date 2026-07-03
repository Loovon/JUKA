"""
Full JUKA site health check script.
Run: venv/Scripts/python.exe check_all.py
"""
import os, sys, glob
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'JUKA.settings')

import django
django.setup()

from django.urls import reverse, NoReverseMatch
from django.template.loader import get_template

errors = []

print("=== URL Resolution ===")
simple_urls = [
    'home', 'search', 'map', 'profile', 'notifications', 'privacy_policy',
    'terms', 'saved_items', 'inbox', 'account_login', 'account_signup',
    'account_logout', 'setup_seller_profile', 'create_advert', 'my_adverts',
    'feedback', 'update_cart', 'cart_detail', 'report_scam',
    'get_unread_counts', 'product_list', 'subscription_plans',
    'django.contrib.sitemaps.views.sitemap', 'robots_txt',
    'my_orders', 'admin_disputes', 'mpesa_callback',
]
for name in simple_urls:
    try:
        reverse(name)
        print(f"  OK  {name}")
    except NoReverseMatch as e:
        errors.append(f"URL FAIL {name}: {e}")
        print(f"  FAIL {name}: {e}")

param_urls = [
    ('product_detail', [1], {}),
    ('my_shop', [], {'seller_id': 1}),
    ('performance', [], {'seller_id': 1}),
    ('save_item', [1], {}),
    ('like_item', [1], {}),
    ('add_to_cart', [1], {}),
    ('remove_from_cart', [1], {}),
    ('add_review', [1], {}),
    ('edit_advert', [], {'pk': 1}),
    ('delete_advert', [], {'pk': 1}),
    ('toggle_advert_status', [], {'pk': 1}),
    ('product_list_by_category', [], {'category_slug': 'test'}),
    ('conversation', [1, 1], {}),
    ('edit_review', [], {'review_id': 1}),
    ('delete_review', [], {'review_id': 1}),
    ('upload_shop_images', [], {'shop_id': 1}),
    ('delete_shop_image', [], {'image_id': 1}),
    ('edit_shop_image', [], {'image_id': 1}),
    ('get_subcategories', [], {'parent_id': 1}),
    ('review_seller', [], {'seller_id': 1}),
    ('track_product_view', [1], {}),
    ('create_order', [1], {}),
    ('order_detail', [], {'order_id': 1}),
    ('initiate_payment', [], {'order_id': 1}),
    ('accept_order', [], {'order_id': 1}),
    ('complete_order', [], {'order_id': 1}),
    ('raise_dispute', [], {'order_id': 1}),
    ('resolve_dispute', [], {'dispute_id': 1}),
    ('upload_evidence', [], {'order_id': 1}),
]
for name, args, kwargs in param_urls:
    try:
        reverse(name, args=args, kwargs=kwargs)
        print(f"  OK  {name}")
    except NoReverseMatch as e:
        errors.append(f"URL FAIL {name}: {e}")
        print(f"  FAIL {name}: {e}")

print("\n=== Module Imports ===")
modules = [
    'JUKA.views', 'JUKA.context_processors', 'JUKA.sitemaps',
    'accounts.views', 'accounts.forms', 'accounts.models',
    'sellers.views', 'sellers.forms', 'sellers.models', 'sellers.admin',
    'customers.views', 'customers.models', 'customers.admin', 'customers.forms',
    'products.views', 'products.models',
    'categories.views', 'categories.models',
    'messaging.views', 'messaging.models',
    'orders.views', 'orders.models',
]
for m in modules:
    try:
        __import__(m)
        print(f"  OK  {m}")
    except Exception as e:
        errors.append(f"IMPORT FAIL {m}: {e}")
        print(f"  FAIL {m}: {e}")

print("\n=== Templates ===")
all_templates = []
for td in ['templates', 'sellers/templates', 'products/templates',
           'messaging/templates', 'customers/templates']:
    for fp in glob.glob(td + '/**/*.html', recursive=True):
        all_templates.append(fp)

seen = set()
for fp in all_templates:
    tname = fp.replace('\\', '/')
    for prefix in ['templates/', 'sellers/templates/', 'products/templates/',
                   'messaging/templates/', 'customers/templates/']:
        if tname.startswith(prefix):
            tname = tname[len(prefix):]
            break
    if tname in seen or not tname.endswith('.html'):
        continue
    seen.add(tname)
    try:
        get_template(tname)
        print(f"  OK  {tname}")
    except Exception as e:
        if 'TemplateDoesNotExist' in type(e).__name__ or 'TemplateSyntaxError' in type(e).__name__:
            errors.append(f"TEMPLATE FAIL {tname}: {e}")
            print(f"  FAIL {tname}: {e}")
        else:
            print(f"  OK  {tname}")

print("\n" + "=" * 50)
if errors:
    print(f"FAILED: {len(errors)} issue(s):")
    for e in errors:
        print(f"  - {e}")
    sys.exit(1)
else:
    print("ALL CHECKS PASSED")
    sys.exit(0)
