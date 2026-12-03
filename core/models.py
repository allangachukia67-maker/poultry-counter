"""
Poultry Counter — data model.
Owner: Allan

Design rules:
- Money is IntegerField (whole KSh). No cents.
- Quantities are IntegerField (whole kg, whole pieces, whole heads).
- No hard deletes on anything that moves money or stock.
- Batches are replaced one after the other (close old, open new).
- Eggs are stored canonically in pieces. 1 tray = 30 pieces.
"""

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone


# =====================================================================
# Base
# =====================================================================
class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


# =====================================================================
# Catalogue
# =====================================================================
class Product(TimeStampedModel):
    CATEGORY_CHOICES = [
        ("egg_tray", "Egg Tray (30 pcs)"),
        ("egg_piece", "Egg (single piece)"),
        ("layer", "Layer Bird"),
        ("broiler", "Broiler Bird"),
        ("kienyeji", "Kienyeji Bird"),
        ("feed", "Feed / Kienyeji Food"),
    ]

    sku = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=120)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES)
    unit = models.CharField(max_length=20, help_text="tray / piece / bird / bag / kg")
    pack_size = models.PositiveIntegerField(
        default=1, help_text="Units per pack. Egg tray = 30, feed bag = 50, others = 1."
    )
    cost_price = models.PositiveIntegerField(default=0)
    sell_price = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["category", "name"]

    def __str__(self):
        return f"{self.name} [{self.sku}]"

    @property
    def cost_per_piece(self) -> int:
        """Cost per canonical unit. Egg piece, feed kg, or one bird."""
        if self.pack_size and self.pack_size > 1:
            return round(self.cost_price / self.pack_size)
        return self.cost_price

    @property
    def is_bird(self) -> bool:
        return self.category in {"layer", "broiler", "kienyeji"}

    @property
    def is_egg(self) -> bool:
        return self.category in {"egg_tray", "egg_piece"}


class PriceHistory(TimeStampedModel):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="price_history")
    price = models.PositiveIntegerField()
    effective_from = models.DateField(default=timezone.now)
    reason = models.CharField(max_length=255, blank=True)
    set_by = models.ForeignKey(User, on_delete=models.PROTECT, null=True, blank=True)

    class Meta:
        ordering = ["-effective_from"]

    def __str__(self):
        return f"{self.product.sku} @ KSh {self.price} from {self.effective_from}"


# =====================================================================
# Batches
# =====================================================================
class Batch(TimeStampedModel):
    TYPE_CHOICES = [
        ("layer", "Layers"),
        ("broiler", "Broilers"),
        ("kienyeji", "Kienyeji"),
    ]
    STATUS_CHOICES = [
        ("active", "Active"),
        ("closed", "Closed"),
    ]

    code = models.CharField(max_length=32, unique=True, help_text="e.g. LAY-2026-01")
    type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    arrival_date = models.DateField()
    age_at_arrival_weeks = models.PositiveIntegerField(default=0)
    initial_qty = models.PositiveIntegerField()
    current_qty = models.PositiveIntegerField()
    supplier = models.CharField(max_length=120, blank=True)
    purchase_cost = models.PositiveIntegerField(default=0)
    pen = models.CharField(max_length=32, default="main")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="active")
    closed_at = models.DateTimeField(null=True, blank=True)
    final_cost_per_egg = models.PositiveIntegerField(null=True, blank=True)
    final_cost_per_bird = models.PositiveIntegerField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-arrival_date", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["status"],
                condition=models.Q(status="active"),
                name="only_one_active_batch",
            ),
        ]

    def __str__(self):
        return f"{self.code} ({self.get_type_display()}, {self.current_qty}/{self.initial_qty})"

    @property
    def mortality_pct(self) -> int:
        if not self.initial_qty:
            return 0
        dead = self.initial_qty - self.current_qty
        return round((dead / self.initial_qty) * 100)


# =====================================================================
# Shifts
# =====================================================================
class Shift(TimeStampedModel):
    SHIFT_CHOICES = [("AM", "AM (morning)"), ("PM", "PM (afternoon)")]
    STATUS_CHOICES = [("open", "Open"), ("closed", "Closed")]

    date = models.DateField(default=timezone.localdate)
    shift_type = models.CharField(max_length=4, choices=SHIFT_CHOICES)
    opened_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="shifts_opened")
    opened_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    opening_cash = models.IntegerField(default=0)
    counted_cash = models.IntegerField(null=True, blank=True)
    expected_cash = models.IntegerField(null=True, blank=True)
    counted_mpesa = models.IntegerField(null=True, blank=True)
    expected_mpesa = models.IntegerField(null=True, blank=True)
    cash_variance = models.IntegerField(null=True, blank=True)

    status = models.CharField(max_length=8, choices=STATUS_CHOICES, default="open")

    class Meta:
        unique_together = [("date", "shift_type")]
        ordering = ["-date", "-shift_type"]

    def __str__(self):
        return f"{self.date} {self.shift_type} [{self.status}]"


# =====================================================================
# Dips
# =====================================================================
class Dip(TimeStampedModel):
    KIND_CHOICES = [("opening", "Opening"), ("closing", "Closing")]

    shift = models.ForeignKey(Shift, on_delete=models.CASCADE, related_name="dips")
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["shift", "kind"]

    def __str__(self):
        return f"{self.shift} — {self.get_kind_display()}"


class DipLine(TimeStampedModel):
    dip = models.ForeignKey(Dip, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, null=True, blank=True)

    trays = models.PositiveIntegerField(default=0)
    loose_pieces = models.PositiveIntegerField(default=0)
    heads = models.PositiveIntegerField(default=0)
    bags = models.PositiveIntegerField(default=0)

    @property
    def total_pieces(self) -> int:
        return self.trays * 30 + self.loose_pieces

    def __str__(self):
        return f"{self.dip} — {self.product.sku}"


# =====================================================================
# Egg collection
# =====================================================================
class EggCollection(TimeStampedModel):
    shift = models.ForeignKey(Shift, on_delete=models.PROTECT, related_name="egg_collections")
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, related_name="egg_collections")
    trays = models.PositiveIntegerField(default=0)
    loose_pieces = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]

    @property
    def total_pieces(self) -> int:
        return self.trays * 30 + self.loose_pieces

    def __str__(self):
        return f"{self.batch.code} — {self.total_pieces} pcs"


# =====================================================================
# Sales
# =====================================================================
class Sale(TimeStampedModel):
    PAYMENT_CHOICES = [("cash", "Cash"), ("mpesa", "M-Pesa"), ("credit", "Credit")]
    STATUS_CHOICES = [("completed", "Completed"), ("reversed", "Reversed")]

    shift = models.ForeignKey(Shift, on_delete=models.PROTECT, related_name="sales")
    receipt_no = models.CharField(max_length=32, unique=True)
    customer = models.ForeignKey("Customer", on_delete=models.SET_NULL, null=True, blank=True)
    payment_method = models.CharField(max_length=8, choices=PAYMENT_CHOICES)
    total = models.IntegerField(default=0)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="completed")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.receipt_no} ({self.get_payment_method_display()} KSh {self.total})"


class SaleItem(TimeStampedModel):
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, null=True, blank=True)
    qty = models.PositiveIntegerField()
    unit_price = models.PositiveIntegerField()

    @property
    def line_total(self) -> int:
        return self.qty * self.unit_price

    def __str__(self):
        return f"{self.product.sku} × {self.qty}"


# =====================================================================
# Feed & Water
# =====================================================================
class FeedConsumption(TimeStampedModel):
    shift = models.ForeignKey(Shift, on_delete=models.PROTECT, related_name="feed_consumption")
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, related_name="feed_consumption")
    product = models.ForeignKey(
        Product, on_delete=models.PROTECT,
        limit_choices_to={"category": "feed"},
    )
    qty_kg = models.PositiveIntegerField()
    unit_cost = models.PositiveIntegerField()
    amount = models.PositiveIntegerField()
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.batch.code} — {self.qty_kg}kg = KSh {self.amount}"


class WaterConsumption(TimeStampedModel):
    SOURCE_CHOICES = [
        ("daily_meter", "Daily meter"),
        ("monthly_bill", "Monthly bill (prorated)"),
        ("estimate", "Estimate"),
    ]

    shift = models.ForeignKey(Shift, on_delete=models.PROTECT, null=True, blank=True,
                              related_name="water_consumption")
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, null=True, blank=True,
                              related_name="water_consumption")
    liters = models.PositiveIntegerField(null=True, blank=True)
    amount = models.PositiveIntegerField()
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES)
    period_month = models.CharField(max_length=7, blank=True, help_text="YYYY-MM")
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        label = self.batch.code if self.batch else "general"
        return f"{label} — KSh {self.amount} ({self.source})"


# =====================================================================
# Losses
# =====================================================================
class Loss(TimeStampedModel):
    CAUSE_CHOICES = [
        ("mortality", "Mortality (death)"),
        ("breakage", "Breakage"),
        ("spoilage", "Spoilage"),
        ("feed_waste", "Feed waste"),
        ("home_use", "Home use / gift"),
        ("theft", "Theft"),
        ("other", "Other"),
    ]

    shift = models.ForeignKey(Shift, on_delete=models.PROTECT, related_name="losses")
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, null=True, blank=True)
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    cause = models.CharField(max_length=20, choices=CAUSE_CHOICES)
    qty = models.PositiveIntegerField()
    value = models.PositiveIntegerField()
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_cause_display()} — {self.product.sku} × {self.qty}"


# =====================================================================
# Money out
# =====================================================================
class Expense(TimeStampedModel):
    shift = models.ForeignKey(Shift, on_delete=models.PROTECT, related_name="expenses")
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, null=True, blank=True)
    category = models.CharField(max_length=64, help_text="rent / wages / transport / vet / bedding / etc.")
    amount = models.PositiveIntegerField()
    paid_method = models.CharField(max_length=8, default="cash")
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.category} — KSh {self.amount}"


class Withdrawal(TimeStampedModel):
    shift = models.ForeignKey(Shift, on_delete=models.PROTECT, related_name="withdrawals")
    amount = models.PositiveIntegerField()
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Draw KSh {self.amount}"


# =====================================================================
# Customers & credit
# =====================================================================
class Customer(TimeStampedModel):
    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=20, blank=True)
    credit_limit = models.PositiveIntegerField(default=0)
    balance = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} (KSh {self.balance})"

    @property
    def over_limit(self) -> bool:
        return self.balance > self.credit_limit


class CreditPayment(TimeStampedModel):
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="payments")
    amount = models.PositiveIntegerField()
    method = models.CharField(max_length=8, default="cash")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.customer.name} paid KSh {self.amount}"


# =====================================================================
# Variances
# =====================================================================
class Variance(TimeStampedModel):
    KIND_CHOICES = [
        ("cash", "Cash"),
        ("eggs", "Eggs"),
        ("birds", "Birds"),
        ("feed", "Feed"),
        ("water", "Water"),
    ]

    shift = models.ForeignKey(Shift, on_delete=models.PROTECT, related_name="variances")
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    product = models.ForeignKey(Product, on_delete=models.PROTECT, null=True, blank=True)
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, null=True, blank=True)
    qty_variance = models.IntegerField(null=True, blank=True)
    ksh_variance = models.IntegerField()
    cause = models.CharField(max_length=64)
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_kind_display()} variance: KSh {self.ksh_variance}"