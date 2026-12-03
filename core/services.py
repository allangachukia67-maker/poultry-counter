"""
Poultry Counter — business logic layer.
All money / stock / variance calculations live here, not in views.
Owner: Allan

All amounts in whole KSh. All quantities in whole units (kg, pieces, heads).
Derived values (cost per egg, lay rate %) rounded to nearest whole number.
"""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .models import (
    Batch, Dip, DipLine, EggCollection, Sale, SaleItem,
    FeedConsumption, WaterConsumption, Loss, Expense, Withdrawal,
    Variance, Shift, CreditPayment, PriceHistory,
)


# ---------------------------------------------------------------- helpers
def as_int(value):
    if value is None:
        return 0
    return int(value)


def get_active_batch():
    return Batch.objects.filter(status="active").order_by("-id").first()


def get_open_shift():
    return Shift.objects.filter(status="open").order_by("-opened_at").first()


def next_receipt_no(shift):
    d = timezone.localdate()
    ymd = d.strftime("%Y%m%d")
    count = Sale.objects.filter(shift=shift).count() + 1
    return f"PC-{ymd}-{count:04d}"


# ---------------------------------------------------------------- shift open
@transaction.atomic
def open_shift(user, date, shift_type, opening_cash, opening_lines):
    if Shift.objects.filter(date=date, shift_type=shift_type).exists():
        raise ValidationError(f"A {shift_type} shift already exists for {date}.")

    shift = Shift.objects.create(
        date=date,
        shift_type=shift_type,
        opened_by=user,
        opening_cash=as_int(opening_cash),
        status="open",
    )
    dip = Dip.objects.create(shift=shift, kind="opening")
    for line in opening_lines:
        DipLine.objects.create(
            dip=dip,
            product=line["product"],
            batch=line.get("batch"),
            trays=as_int(line.get("trays")),
            loose_pieces=as_int(line.get("loose_pieces")),
            heads=as_int(line.get("heads")),
            bags=as_int(line.get("bags")),
        )
    return shift


# ---------------------------------------------------------------- sales
@transaction.atomic
def record_sale(shift, items, payment_method, customer=None):
    if shift.status != "open":
        raise ValidationError("Cannot sell on a closed shift.")

    total = sum(as_int(i["qty"]) * as_int(i["unit_price"]) for i in items)

    # credit rules
    if payment_method == "credit":
        if not customer:
            raise ValidationError("Choose a customer for a credit sale.")
        limit = as_int(customer.credit_limit)
        if limit and as_int(customer.balance) + total > limit:
            raise ValidationError(
                f"{customer.name} would owe KSh {as_int(customer.balance) + total}, "
                f"which is over their limit of KSh {limit}."
            )

    receipt = next_receipt_no(shift)

    sale = Sale.objects.create(
        shift=shift,
        receipt_no=receipt,
        payment_method=payment_method,
        customer=customer,
        total=total,
        status="completed",
    )
    for i in items:
        SaleItem.objects.create(
            sale=sale,
            product=i["product"],
            batch=i.get("batch"),
            qty=as_int(i["qty"]),
            unit_price=as_int(i["unit_price"]),
        )
        if i["product"].is_bird and i.get("batch"):
            batch = i["batch"]
            batch.current_qty = max(batch.current_qty - as_int(i["qty"]), 0)
            batch.save(update_fields=["current_qty"])

    if payment_method == "credit" and customer:
        customer.balance = as_int(customer.balance) + total
        customer.save(update_fields=["balance"])

    return sale


@transaction.atomic
def reverse_sale(sale):
    """
    Undo a sale without deleting it. The sale stays in the records, marked
    'reversed', and is ignored by the dashboard and the shift-close maths.
    Only sales on the currently OPEN shift can be reversed.
    """
    if sale.status == "reversed":
        raise ValidationError("This sale is already reversed.")
    if sale.shift.status != "open":
        raise ValidationError("Only sales from the open shift can be reversed.")

    # put birds back if this sale removed them from the batch
    for item in sale.items.select_related("product", "batch"):
        if item.product.is_bird and item.batch:
            batch = item.batch
            if batch.status != "active":
                raise ValidationError(
                    f"Batch {batch.code} is closed, so its birds cannot be put back."
                )
            batch.current_qty = min(batch.current_qty + item.qty, batch.initial_qty)
            batch.save(update_fields=["current_qty"])

    # take the amount off the customer's credit balance
    if sale.payment_method == "credit" and sale.customer:
        customer = sale.customer
        customer.balance = max(as_int(customer.balance) - as_int(sale.total), 0)
        customer.save(update_fields=["balance"])

    sale.status = "reversed"
    sale.save(update_fields=["status", "updated_at"])
    return sale


# ---------------------------------------------------------------- credit payments
@transaction.atomic
def record_credit_payment(shift, customer, amount, method="cash"):
    """
    A customer pays off part (or all) of what they owe.
    The money lands in the open shift's drawer (cash) or M-Pesa total,
    so close_shift adds it to the expected amounts.
    """
    if shift.status != "open":
        raise ValidationError("Open a shift before taking a credit payment.")
    amount = as_int(amount)
    if amount <= 0:
        raise ValidationError("Amount must be more than zero.")
    if amount > as_int(customer.balance):
        raise ValidationError(
            f"{customer.name} only owes KSh {as_int(customer.balance)}."
        )
    payment = CreditPayment.objects.create(
        customer=customer, amount=amount, method=method,
    )
    customer.balance = as_int(customer.balance) - amount
    customer.save(update_fields=["balance"])
    return payment


# ---------------------------------------------------------------- prices
@transaction.atomic
def change_price(product, new_price, reason, user=None):
    new_price = as_int(new_price)
    if new_price == as_int(product.sell_price):
        raise ValidationError("That is already the current price.")
    PriceHistory.objects.create(
        product=product, price=new_price,
        effective_from=timezone.localdate(),
        reason=reason, set_by=user,
    )
    product.sell_price = new_price
    product.save(update_fields=["sell_price", "updated_at"])
    return product


# ---------------------------------------------------------------- collection
@transaction.atomic
def record_egg_collection(shift, batch, trays, loose_pieces):
    if shift.status != "open":
        raise ValidationError("Cannot record collection on a closed shift.")
    return EggCollection.objects.create(
        shift=shift, batch=batch,
        trays=as_int(trays), loose_pieces=as_int(loose_pieces),
    )


# ---------------------------------------------------------------- feed & water
@transaction.atomic
def record_feed(shift, batch, product, qty_kg, note=""):
    if shift.status != "open":
        raise ValidationError("Cannot record feed on a closed shift.")
    qty_kg = as_int(qty_kg)
    unit_cost = product.cost_per_piece  # KSh per kg
    amount = qty_kg * unit_cost
    return FeedConsumption.objects.create(
        shift=shift, batch=batch, product=product,
        qty_kg=qty_kg, unit_cost=unit_cost, amount=amount, note=note,
    )


@transaction.atomic
def record_water(shift, batch, amount, source, liters=None, period_month="", note=""):
    return WaterConsumption.objects.create(
        shift=shift, batch=batch, amount=as_int(amount),
        source=source, liters=as_int(liters) if liters else None,
        period_month=period_month, note=note,
    )


# ---------------------------------------------------------------- losses
@transaction.atomic
def record_loss(shift, batch, product, cause, qty, note=""):
    if shift.status != "open":
        raise ValidationError("Cannot record loss on a closed shift.")
    qty = as_int(qty)
    value = qty * product.cost_per_piece

    loss = Loss.objects.create(
        shift=shift, batch=batch, product=product,
        cause=cause, qty=qty, value=value, note=note,
    )
    if cause == "mortality" and batch:
        batch.current_qty = max(batch.current_qty - qty, 0)
        batch.save(update_fields=["current_qty"])
    return loss


# ---------------------------------------------------------------- money out
@transaction.atomic
def record_expense(shift, category, amount, paid_method="cash", batch=None, note=""):
    return Expense.objects.create(
        shift=shift, batch=batch, category=category,
        amount=as_int(amount), paid_method=paid_method, note=note,
    )


@transaction.atomic
def record_withdrawal(shift, amount, note=""):
    return Withdrawal.objects.create(shift=shift, amount=as_int(amount), note=note)


# ---------------------------------------------------------------- expected stock
def expected_eggs(shift, batch):
    opening = sum(
        line.total_pieces
        for line in DipLine.objects.filter(
            dip__shift=shift, dip__kind="opening", batch=batch,
            product__category__in=["egg_tray", "egg_piece"],
        )
    )

    collected = sum(
        c.total_pieces
        for c in EggCollection.objects.filter(shift=shift, batch=batch)
    )

    sold = 0
    for item in SaleItem.objects.filter(
        sale__shift=shift, sale__status="completed"
    ).select_related("product"):
        if item.product.category == "egg_tray":
            sold += item.qty * item.product.pack_size
        elif item.product.category == "egg_piece":
            sold += item.qty

    lost = 0
    for loss in Loss.objects.filter(
        shift=shift, batch=batch,
        cause__in=["breakage", "spoilage", "home_use", "theft", "other"],
    ).select_related("product"):
        if loss.product.category == "egg_tray":
            lost += loss.qty * loss.product.pack_size
        elif loss.product.category == "egg_piece":
            lost += loss.qty

    return {
        "opening": opening,
        "collected": collected,
        "sold": sold,
        "lost": lost,
        "expected": opening + collected - sold - lost,
    }


# ---------------------------------------------------------------- batch costing
def batch_costs(batch):
    feed = FeedConsumption.objects.filter(batch=batch).aggregate(s=Sum("amount"))["s"] or 0
    water = WaterConsumption.objects.filter(batch=batch).aggregate(s=Sum("amount"))["s"] or 0
    other = Expense.objects.filter(batch=batch).aggregate(s=Sum("amount"))["s"] or 0

    eggs = sum(c.total_pieces for c in EggCollection.objects.filter(batch=batch))

    egg_losses = 0
    for loss in Loss.objects.filter(
        batch=batch,
        cause__in=["breakage", "spoilage", "home_use", "theft", "other"],
    ).select_related("product"):
        if loss.product.category == "egg_tray":
            egg_losses += loss.qty * loss.product.pack_size
        elif loss.product.category == "egg_piece":
            egg_losses += loss.qty

    total_cost = batch.purchase_cost + feed + water + other
    sellable = max(eggs - egg_losses, 0)
    cost_per_egg = round(total_cost / sellable) if sellable else 0

    return {
        "purchase_cost": batch.purchase_cost,
        "feed": feed,
        "water": water,
        "other_expenses": other,
        "total_cost": total_cost,
        "eggs_collected": eggs,
        "egg_losses": egg_losses,
        "sellable_eggs": sellable,
        "cost_per_egg": cost_per_egg,
        "cost_per_tray": cost_per_egg * 30,
    }


def lay_rate(batch, days=7):
    since = timezone.localdate() - timedelta(days=days)
    collections = EggCollection.objects.filter(
        batch=batch, created_at__date__gte=since
    )
    by_day = {}
    for c in collections:
        d = timezone.localtime(c.created_at).date()
        by_day[d] = by_day.get(d, 0) + c.total_pieces

    if not by_day or not batch.current_qty:
        return {"avg": 0, "days": []}

    per_day = []
    for d in sorted(by_day):
        eggs = by_day[d]
        pct = round((eggs / batch.current_qty) * 100)
        per_day.append({"date": d, "eggs": eggs, "pct": pct})

    avg = round(sum(p["pct"] for p in per_day) / len(per_day))
    return {"avg": avg, "days": per_day}


# ---------------------------------------------------------------- shift close
@transaction.atomic
def close_shift(shift, counted_cash, counted_mpesa, closing_lines, causes):
    if shift.status != "open":
        raise ValidationError("Shift is not open.")

    if not FeedConsumption.objects.filter(shift=shift).exists():
        raise ValidationError(
            "Feed consumption has not been logged today. "
            "Record at least one feed entry before closing the shift."
        )

    if not closing_lines:
        raise ValidationError("Closing dips are required before closing the shift.")

    closing = Dip.objects.create(shift=shift, kind="closing")
    for line in closing_lines:
        DipLine.objects.create(
            dip=closing,
            product=line["product"],
            batch=line.get("batch"),
            trays=as_int(line.get("trays")),
            loose_pieces=as_int(line.get("loose_pieces")),
            heads=as_int(line.get("heads")),
            bags=as_int(line.get("bags")),
        )

    cash_sales = Sale.objects.filter(
        shift=shift, payment_method="cash", status="completed"
    ).aggregate(s=Sum("total"))["s"] or 0
    mpesa_sales = Sale.objects.filter(
        shift=shift, payment_method="mpesa", status="completed"
    ).aggregate(s=Sum("total"))["s"] or 0

    # credit payments taken while this shift was open
    cash_pay = CreditPayment.objects.filter(
        created_at__gte=shift.opened_at, method="cash"
    ).aggregate(s=Sum("amount"))["s"] or 0
    mpesa_pay = CreditPayment.objects.filter(
        created_at__gte=shift.opened_at, method="mpesa"
    ).aggregate(s=Sum("amount"))["s"] or 0

    cash_exp = Expense.objects.filter(shift=shift, paid_method="cash").aggregate(s=Sum("amount"))["s"] or 0
    wd = Withdrawal.objects.filter(shift=shift).aggregate(s=Sum("amount"))["s"] or 0

    expected_cash = as_int(shift.opening_cash) + cash_sales + cash_pay - cash_exp - wd
    expected_mpesa = mpesa_sales + mpesa_pay
    counted_cash = as_int(counted_cash)
    counted_mpesa = as_int(counted_mpesa)
    cash_var = counted_cash - expected_cash
    mpesa_var = counted_mpesa - expected_mpesa

    shift.counted_cash = counted_cash
    shift.expected_cash = expected_cash
    shift.counted_mpesa = counted_mpesa
    shift.expected_mpesa = expected_mpesa
    shift.cash_variance = cash_var
    shift.closed_at = timezone.now()
    shift.status = "closed"
    shift.save()

    results = {
        "cash": {"expected": expected_cash, "counted": counted_cash, "variance": cash_var},
        "mpesa": {"expected": expected_mpesa, "counted": counted_mpesa, "variance": mpesa_var},
        "eggs": [],
        "birds": [],
    }

    if cash_var != 0:
        Variance.objects.create(
            shift=shift, kind="cash", ksh_variance=cash_var,
            cause=causes.get("cash", "unexplained"),
            note=causes.get("cash_note", ""),
        )

    batch_ids = {l["batch"].id for l in closing_lines if l.get("batch")}
    for batch_id in batch_ids:
        batch = Batch.objects.get(id=batch_id)
        exp = expected_eggs(shift, batch)
        counted = sum(
            l.total_pieces for l in closing.lines.filter(batch=batch)
            if l.product.category in ["egg_tray", "egg_piece"]
        )
        v = counted - exp["expected"]
        cost_info = batch_costs(batch)
        cpp = cost_info["cost_per_egg"] or 9
        ksh = v * cpp

        results["eggs"].append({
            "batch": batch,
            "expected": exp["expected"],
            "counted": counted,
            "variance": v,
            "ksh": ksh,
        })
        if v != 0:
            Variance.objects.create(
                shift=shift, kind="eggs", batch=batch,
                qty_variance=v, ksh_variance=ksh,
                cause=causes.get(f"eggs_{batch_id}", "miscount"),
                note=causes.get(f"eggs_note_{batch_id}", ""),
            )

    for line in closing.lines.filter(batch__isnull=False).exclude(heads=0):
        if not line.product.is_bird:
            continue
        batch = line.batch
        v = line.heads - batch.current_qty
        if v != 0:
            cost_per_bird = round(batch.purchase_cost / batch.initial_qty) if batch.initial_qty else 0
            ksh = v * cost_per_bird
            Variance.objects.create(
                shift=shift, kind="birds", batch=batch,
                qty_variance=v, ksh_variance=ksh,
                cause=causes.get("birds", "unrecorded_death"),
                note=causes.get("birds_note", ""),
            )
            results["birds"].append({"batch": batch, "variance": v, "ksh": ksh})

    return results


# ---------------------------------------------------------------- batch close / delete
@transaction.atomic
def close_batch(batch):
    if batch.status != "active":
        raise ValidationError("Batch is not active.")
    if batch.current_qty > 0:
        raise ValidationError(
            f"Batch still has {batch.current_qty} birds. "
            f"Sell or record mortality for all of them before closing."
        )
    costs = batch_costs(batch)
    batch.status = "closed"
    batch.closed_at = timezone.now()
    batch.final_cost_per_egg = costs["cost_per_egg"]
    batch.final_cost_per_bird = (
        round(costs["total_cost"] / batch.initial_qty) if batch.initial_qty else 0
    )
    batch.save()
    return costs


def batch_activity(batch):
    """Counts of everything tied to a batch. Empty dict = safe to delete."""
    counts = {
        "egg collections": EggCollection.objects.filter(batch=batch).count(),
        "feed entries": FeedConsumption.objects.filter(batch=batch).count(),
        "water entries": WaterConsumption.objects.filter(batch=batch).count(),
        "losses": Loss.objects.filter(batch=batch).count(),
        "expenses": Expense.objects.filter(batch=batch).count(),
        "sale items": SaleItem.objects.filter(batch=batch).count(),
        "variances": Variance.objects.filter(batch=batch).count(),
        "shift records": DipLine.objects.filter(batch=batch).count(),
    }
    return {k: v for k, v in counts.items() if v}


@transaction.atomic
def delete_batch(batch):
    """Delete a batch that was created by mistake (no activity at all)."""
    activity = batch_activity(batch)
    if activity:
        detail = ", ".join(f"{v} {k}" for k, v in activity.items())
        raise ValidationError(
            f"Cannot delete {batch.code}: it already has {detail}. "
            f"Close the batch instead."
        )
    code = batch.code
    batch.delete()
    return code

    # ---------------------------------------------------------------- backups
import sqlite3
from pathlib import Path
from django.conf import settings as _settings

BACKUP_DIR = Path(_settings.BASE_DIR) / "backups"
BACKUP_DIR.mkdir(exist_ok=True)


def create_backup(auto=False):
    """
    Snapshot the SQLite database into backups/ with a timestamp.
    Uses SQLite's own .backup API — safe even mid-write.
    Returns the destination Path.
    """
    db_path = _settings.DATABASES["default"]["NAME"]
    if not Path(db_path).exists():
        raise ValidationError("Database file not found.")

    ts = timezone.localtime().strftime("%Y-%m-%d_%H%M%S")
    suffix = "_auto" if auto else ""
    dest = BACKUP_DIR / f"backup_{ts}{suffix}.db"

    src = sqlite3.connect(db_path)
    dst = sqlite3.connect(dest)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()

    return dest


def prune_backups(keep=14):
    """Keep only the newest N backups."""
    files = sorted(
        BACKUP_DIR.glob("backup_*.db"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for old in files[keep:]:
        old.unlink(missing_ok=True)


def daily_backup_if_needed():
    """
    Make at most one automatic backup per calendar day.
    Returns the backup Path, or None if one already existed.
    """
    today = timezone.localdate().isoformat()
    existing = list(BACKUP_DIR.glob(f"backup_{today}*_auto.db"))
    if existing:
        return None
    path = create_backup(auto=True)
    prune_backups()
    return path


def list_backups(limit=50):
    """Return a list of {name, size_kb, modified, path} for the UI."""
    if not BACKUP_DIR.exists():
        return []
    files = sorted(
        BACKUP_DIR.glob("backup_*.db"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )[:limit]
    return [
        {
            "name": f.name,
            "size_kb": round(f.stat().st_size / 1024, 1),
            "modified": timezone.localtime(timezone.datetime.fromtimestamp(f.stat().st_mtime)),
            "path": f,
        }
        for f in files
    ]