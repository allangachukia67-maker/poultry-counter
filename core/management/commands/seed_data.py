"""
Seed the products table with the Poultry Counter default catalogue.
Run once:  python manage.py seed_data
"""

from django.core.management.base import BaseCommand

from core.models import Product


SEED = [
    # sku,        name,                 category,    unit,   pack, cost,  sell
    ("EGG-TRAY", "Egg Tray (30 pcs)",   "egg_tray",  "tray",   30, 270,   360),
    ("EGG-PC",   "Egg (single piece)",  "egg_piece", "piece",   1,   9,    15),
    ("LAYER",    "Layer Bird",          "layer",     "bird",    1, 450,   700),
    ("BROILER",  "Broiler Bird",        "broiler",   "bird",    1, 280,   450),
    ("KIENYEJI", "Kienyeji Bird",       "kienyeji",  "bird",    1, 320,   600),
    ("FEED-LAY", "Layers Mash (50kg)",  "feed",      "bag",    50, 2600, 2900),
]


class Command(BaseCommand):
    help = "Seed default products (idempotent)."

    def handle(self, *args, **options):
        created = 0
        for sku, name, category, unit, pack, cost, sell in SEED:
            obj, was_created = Product.objects.update_or_create(
                sku=sku,
                defaults={
                    "name": name,
                    "category": category,
                    "unit": unit,
                    "pack_size": pack,
                    "cost_price": cost,
                    "sell_price": sell,
                    "active": True,
                },
            )
            if was_created:
                created += 1
            self.stdout.write(f"  {'+' if was_created else '='} {obj}")
        self.stdout.write(self.style.SUCCESS(
            f"Done. {created} new, {len(SEED) - created} updated."
        ))