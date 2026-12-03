"""Poultry Counter — views. Owner: Allan"""

from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Count, F, Q, Sum
from django.http import FileResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import services
from .forms import (
    OpenShiftForm, SaleForm, EggCollectionForm, FeedForm, WaterForm,
    LossForm, ExpenseForm, WithdrawalForm, CloseShiftForm, NewBatchForm,
    PriceChangeForm, CustomerForm, CreditPaymentForm,
)
from .models import (
    Batch, Product, Sale, SaleItem, Variance, Expense, Loss, Shift,
    FeedConsumption, WaterConsumption, EggCollection, Withdrawal,
    Customer, CreditPayment, PriceHistory,
)


# ---------------------------------------------------------------- dashboard
@login_required
def dashboard(request):
    today = timezone.localdate()
    active_batch = services.get_active_batch()
    open_shift = services.get_open_shift()

    today_sales_qs = Sale.objects.filter(shift__date=today, status="completed")
    cash = today_sales_qs.filter(payment_method="cash").aggregate(s=Sum("total"))["s"] or 0
    mpesa = today_sales_qs.filter(payment_method="mpesa").aggregate(s=Sum("total"))["s"] or 0
    credit = today_sales_qs.filter(payment_method="credit").aggregate(s=Sum("total"))["s"] or 0
    total_sales = cash + mpesa + credit

    today_variances = Variance.objects.filter(shift__date=today)
    total_var_ksh = today_variances.aggregate(s=Sum("ksh_variance"))["s"] or 0

    batch_info = services.batch_costs(active_batch) if active_batch else None
    lay = services.lay_rate(active_batch) if active_batch else None

    context = {
        "today": today,
        "active_batch": active_batch,
        "open_shift": open_shift,
        "cash": cash,
        "mpesa": mpesa,
        "credit": credit,
        "total_sales": total_sales,
        "total_var_ksh": total_var_ksh,
        "today_variances": today_variances,
        "batch_info": batch_info,
        "lay": lay,
    }
    return render(request, "core/dashboard.html", context)


# ---------------------------------------------------------------- shift
@login_required
def open_shift(request):
    if services.get_open_shift():
        messages.warning(request, "There is already an open shift. Close it first.")
        return redirect("core:dashboard")

    active_batch = services.get_active_batch()

    if request.method == "POST":
        form = OpenShiftForm(request.POST)
        if form.is_valid():
            try:
                egg_product = Product.objects.filter(
                    category__in=["egg_tray", "egg_piece"]
                ).first()
                feed_product = Product.objects.filter(category="feed").first()
                bird_product = (
                    Product.objects.filter(category=active_batch.type).first()
                    if active_batch else None
                )

                lines = []
                if egg_product:
                    lines.append({
                        "product": egg_product, "batch": active_batch,
                        "trays": form.cleaned_data["egg_trays"] or 0,
                        "loose_pieces": form.cleaned_data["egg_loose"] or 0,
                    })
                if bird_product and active_batch:
                    lines.append({
                        "product": bird_product, "batch": active_batch,
                        "heads": form.cleaned_data["bird_count"] or 0,
                    })
                if feed_product:
                    lines.append({
                        "product": feed_product, "batch": active_batch,
                        "bags": form.cleaned_data["feed_bags"] or 0,
                    })

                services.open_shift(
                    user=request.user,
                    date=form.cleaned_data["date"],
                    shift_type=form.cleaned_data["shift_type"],
                    opening_cash=form.cleaned_data["opening_cash"],
                    opening_lines=lines,
                )
                messages.success(request, "Shift opened.")
                return redirect("core:dashboard")
            except ValidationError as e:
                form.add_error(None, e.message)
    else:
        form = OpenShiftForm(initial={
            "date": timezone.localdate(),
            "shift_type": "AM",
        })

    return render(request, "core/open_shift.html", {
        "form": form,
        "active_batch": active_batch,
    })


@login_required
def close_shift(request):
    shift = services.get_open_shift()
    if not shift:
        messages.warning(request, "No open shift to close.")
        return redirect("core:dashboard")

    if request.method == "POST":
        form = CloseShiftForm(request.POST)
        if form.is_valid():
            active_batch = services.get_active_batch()
            egg_product = Product.objects.filter(
                category__in=["egg_tray", "egg_piece"]
            ).first()
            feed_product = Product.objects.filter(category="feed").first()
            bird_product = (
                Product.objects.filter(category=active_batch.type).first()
                if active_batch else None
            )

            closing_lines = []
            if egg_product:
                closing_lines.append({
                    "product": egg_product, "batch": active_batch,
                    "trays": form.cleaned_data["egg_trays"] or 0,
                    "loose_pieces": form.cleaned_data["egg_loose"] or 0,
                })
            if bird_product and active_batch:
                closing_lines.append({
                    "product": bird_product, "batch": active_batch,
                    "heads": form.cleaned_data["bird_count"] or 0,
                })
            if feed_product:
                closing_lines.append({
                    "product": feed_product, "batch": active_batch,
                    "bags": form.cleaned_data["feed_bags"] or 0,
                })

            causes = {
                "cash": form.cleaned_data["cash_cause"] or "unexplained",
                "cash_note": form.cleaned_data["cash_note"] or "",
            }

            try:
                results = services.close_shift(
                    shift=shift,
                    counted_cash=form.cleaned_data["counted_cash"],
                    counted_mpesa=form.cleaned_data["counted_mpesa"],
                    closing_lines=closing_lines,
                    causes=causes,
                )
                messages.success(request, "Shift closed.")
                return render(request, "core/close_shift_result.html", {
                    "shift": shift,
                    "results": results,
                })
            except ValidationError as e:
                form.add_error(None, e.message)
    else:
        form = CloseShiftForm()

    return render(request, "core/close_shift.html", {
        "form": form, "shift": shift,
    })


# ---------------------------------------------------------------- sale
@login_required
def sell(request):
    shift = services.get_open_shift()
    if not shift:
        messages.warning(request, "Open a shift before selling.")
        return redirect("core:open_shift")

    if request.method == "POST":
        form = SaleForm(request.POST)
        if form.is_valid():
            try:
                batch = services.get_active_batch()
                services.record_sale(
                    shift=shift,
                    items=[{
                        "product": form.cleaned_data["product"],
                        "batch": batch,
                        "qty": form.cleaned_data["qty"],
                        "unit_price": form.cleaned_data["unit_price"],
                    }],
                    payment_method=form.cleaned_data["payment_method"],
                    customer=form.cleaned_data["customer"],
                )
                messages.success(request, "Sale recorded.")
                return redirect("core:sell")
            except ValidationError as e:
                form.add_error(None, e.message)
    else:
        form = SaleForm(initial={"payment_method": "cash"})

    sales_today = Sale.objects.filter(
        shift=shift, status="completed"
    ).order_by("-created_at")[:15]

    return render(request, "core/sell.html", {
        "form": form, "shift": shift, "sales_today": sales_today,
    })


@login_required
@require_POST
def reverse_sale(request, sale_id):
    sale = get_object_or_404(Sale, id=sale_id)
    try:
        services.reverse_sale(sale)
        messages.success(request, f"Sale {sale.receipt_no} reversed.")
    except ValidationError as e:
        messages.error(request, e.message)
    return redirect("core:sell")


# ---------------------------------------------------------------- collection
@login_required
def collection(request):
    shift = services.get_open_shift()
    batch = services.get_active_batch()
    if not shift or not batch:
        messages.warning(request, "Open a shift and have an active batch first.")
        return redirect("core:dashboard")

    if request.method == "POST":
        form = EggCollectionForm(request.POST)
        if form.is_valid():
            try:
                services.record_egg_collection(
                    shift=shift, batch=batch,
                    trays=form.cleaned_data["trays"] or 0,
                    loose_pieces=form.cleaned_data["loose_pieces"] or 0,
                )
                messages.success(request, "Collection recorded.")
                return redirect("core:collection")
            except ValidationError as e:
                form.add_error(None, e.message)
    else:
        form = EggCollectionForm()

    today_collections = shift.egg_collections.all().order_by("-created_at")
    total_today = sum(c.total_pieces for c in today_collections)

    return render(request, "core/collection.html", {
        "form": form, "shift": shift, "batch": batch,
        "today_collections": today_collections, "total_today": total_today,
    })


# ---------------------------------------------------------------- feed
@login_required
def feed(request):
    shift = services.get_open_shift()
    batch = services.get_active_batch()
    if not shift or not batch:
        messages.warning(request, "Open a shift and have an active batch first.")
        return redirect("core:dashboard")

    if request.method == "POST":
        form = FeedForm(request.POST)
        if form.is_valid():
            try:
                services.record_feed(
                    shift=shift, batch=batch,
                    product=form.cleaned_data["product"],
                    qty_kg=form.cleaned_data["qty_kg"],
                    note=form.cleaned_data["note"],
                )
                messages.success(request, "Feed logged.")
                return redirect("core:feed")
            except ValidationError as e:
                form.add_error(None, e.message)
    else:
        form = FeedForm()

    today_feed = shift.feed_consumption.all().order_by("-created_at")
    total_kg = sum(f.qty_kg for f in today_feed)
    total_ksh = sum(f.amount for f in today_feed)

    return render(request, "core/feed.html", {
        "form": form, "shift": shift, "batch": batch,
        "today_feed": today_feed, "total_kg": total_kg, "total_ksh": total_ksh,
    })


# ---------------------------------------------------------------- water
@login_required
def water(request):
    shift = services.get_open_shift()
    batch = services.get_active_batch()
    if not shift:
        messages.warning(request, "Open a shift first.")
        return redirect("core:dashboard")

    if request.method == "POST":
        form = WaterForm(request.POST)
        if form.is_valid():
            try:
                services.record_water(
                    shift=shift, batch=batch,
                    amount=form.cleaned_data["amount"],
                    source=form.cleaned_data["source"],
                    period_month=form.cleaned_data["period_month"],
                    note=form.cleaned_data["note"],
                )
                messages.success(request, "Water logged.")
                return redirect("core:water")
            except ValidationError as e:
                form.add_error(None, e.message)
    else:
        form = WaterForm(initial={
            "source": "monthly_bill",
            "period_month": timezone.localdate().strftime("%Y-%m"),
        })

    today_water = shift.water_consumption.all().order_by("-created_at")
    total_ksh = sum(w.amount for w in today_water)

    return render(request, "core/water.html", {
        "form": form, "shift": shift, "batch": batch,
        "today_water": today_water, "total_ksh": total_ksh,
    })


# ---------------------------------------------------------------- loss
@login_required
def loss(request):
    shift = services.get_open_shift()
    batch = services.get_active_batch()
    if not shift:
        messages.warning(request, "Open a shift first.")
        return redirect("core:dashboard")

    if request.method == "POST":
        form = LossForm(request.POST)
        if form.is_valid():
            try:
                services.record_loss(
                    shift=shift, batch=batch,
                    product=form.cleaned_data["product"],
                    cause=form.cleaned_data["cause"],
                    qty=form.cleaned_data["qty"],
                    note=form.cleaned_data["note"],
                )
                messages.success(request, "Loss recorded.")
                return redirect("core:loss")
            except ValidationError as e:
                form.add_error(None, e.message)
    else:
        form = LossForm()

    today_losses = shift.losses.all().order_by("-created_at")
    total_ksh = sum(l.value for l in today_losses)

    return render(request, "core/loss.html", {
        "form": form, "shift": shift, "batch": batch,
        "today_losses": today_losses, "total_ksh": total_ksh,
    })


# ---------------------------------------------------------------- expense
@login_required
def expense(request):
    shift = services.get_open_shift()
    batch = services.get_active_batch()
    if not shift:
        messages.warning(request, "Open a shift first.")
        return redirect("core:dashboard")

    if request.method == "POST":
        form = ExpenseForm(request.POST)
        if form.is_valid():
            try:
                services.record_expense(
                    shift=shift, batch=batch,
                    category=form.cleaned_data["category"],
                    amount=form.cleaned_data["amount"],
                    paid_method=form.cleaned_data["paid_method"],
                    note=form.cleaned_data["note"],
                )
                messages.success(request, "Expense recorded.")
                return redirect("core:expense")
            except ValidationError as e:
                form.add_error(None, e.message)
    else:
        form = ExpenseForm()

    today_expenses = shift.expenses.all().order_by("-created_at")
    total_ksh = sum(e.amount for e in today_expenses)

    return render(request, "core/expense.html", {
        "form": form, "shift": shift, "batch": batch,
        "today_expenses": today_expenses, "total_ksh": total_ksh,
    })


# ---------------------------------------------------------------- withdrawal
@login_required
def withdrawal(request):
    shift = services.get_open_shift()
    if not shift:
        messages.warning(request, "Open a shift first.")
        return redirect("core:dashboard")

    if request.method == "POST":
        form = WithdrawalForm(request.POST)
        if form.is_valid():
            services.record_withdrawal(
                shift=shift,
                amount=form.cleaned_data["amount"],
                note=form.cleaned_data["note"],
            )
            messages.success(request, "Withdrawal recorded.")
            return redirect("core:dashboard")
    else:
        form = WithdrawalForm()

    return render(request, "core/withdrawal.html", {
        "form": form, "shift": shift,
    })


# ---------------------------------------------------------------- batches
@login_required
def batch_list(request):
    batches = Batch.objects.all().order_by("-arrival_date", "-id")
    return render(request, "core/batch_list.html", {"batches": batches})


@login_required
def new_batch(request):
    if services.get_active_batch():
        messages.warning(request, "There is already an active batch. Close it first.")
        return redirect("core:batch_list")

    if request.method == "POST":
        form = NewBatchForm(request.POST)
        if form.is_valid():
            batch = form.save(commit=False)
            batch.current_qty = batch.initial_qty
            batch.status = "active"
            batch.save()
            messages.success(request, f"Batch {batch.code} opened.")
            return redirect("core:batch_detail", batch_id=batch.id)
    else:
        form = NewBatchForm()

    return render(request, "core/new_batch.html", {"form": form})


@login_required
def batch_detail(request, batch_id):
    batch = get_object_or_404(Batch, id=batch_id)
    costs = services.batch_costs(batch)
    lay = services.lay_rate(batch) if batch.type == "layer" else None
    collections_recent = batch.egg_collections.all().order_by("-created_at")[:15]
    feed_recent = batch.feed_consumption.all().order_by("-created_at")[:10]
    can_delete = not services.batch_activity(batch)

    return render(request, "core/batch_detail.html", {
        "batch": batch,
        "costs": costs,
        "lay": lay,
        "collections_recent": collections_recent,
        "feed_recent": feed_recent,
        "can_delete": can_delete,
    })


@login_required
def close_batch_view(request, batch_id):
    batch = get_object_or_404(Batch, id=batch_id)
    if request.method == "POST":
        try:
            services.close_batch(batch)
            messages.success(request, f"Batch {batch.code} closed.")
            return redirect("core:batch_list")
        except ValidationError as e:
            messages.error(request, e.message)
    return render(request, "core/close_batch.html", {"batch": batch})


@login_required
@require_POST
def delete_batch_view(request, batch_id):
    batch = get_object_or_404(Batch, id=batch_id)
    try:
        code = services.delete_batch(batch)
        messages.success(request, f"Batch {code} deleted.")
        return redirect("core:batch_list")
    except ValidationError as e:
        messages.error(request, e.message)
        return redirect("core:batch_detail", batch_id=batch.id)


# ---------------------------------------------------------------- customers & credit
@login_required
def customers(request):
    if request.method == "POST":
        form = CustomerForm(request.POST)
        if form.is_valid():
            c = form.save()
            messages.success(request, f"Customer {c.name} added.")
            return redirect("core:customers")
    else:
        form = CustomerForm(initial={"credit_limit": 0})

    customer_list = Customer.objects.all().order_by("-balance", "name")
    total_owed = customer_list.aggregate(s=Sum("balance"))["s"] or 0

    return render(request, "core/customers.html", {
        "form": form, "customers": customer_list, "total_owed": total_owed,
    })


@login_required
def customer_detail(request, customer_id):
    customer = get_object_or_404(Customer, id=customer_id)
    shift = services.get_open_shift()

    if request.method == "POST":
        form = CreditPaymentForm(request.POST)
        if not shift:
            messages.error(request, "Open a shift first, so the money lands in a shift.")
            return redirect("core:customer_detail", customer_id=customer.id)
        if form.is_valid():
            try:
                services.record_credit_payment(
                    shift=shift, customer=customer,
                    amount=form.cleaned_data["amount"],
                    method=form.cleaned_data["method"],
                )
                messages.success(request, "Payment recorded.")
                return redirect("core:customer_detail", customer_id=customer.id)
            except ValidationError as e:
                form.add_error(None, e.message)
    else:
        form = CreditPaymentForm()

    payments = customer.payments.all().order_by("-created_at")[:20]
    credit_sales = Sale.objects.filter(
        customer=customer, payment_method="credit"
    ).order_by("-created_at")[:20]

    return render(request, "core/customer_detail.html", {
        "customer": customer, "form": form, "shift": shift,
        "payments": payments, "credit_sales": credit_sales,
    })


# ---------------------------------------------------------------- prices
@login_required
def prices(request):
    if request.method == "POST":
        form = PriceChangeForm(request.POST)
        if form.is_valid():
            try:
                p = services.change_price(
                    product=form.cleaned_data["product"],
                    new_price=form.cleaned_data["new_sell_price"],
                    reason=form.cleaned_data["reason"],
                    user=request.user,
                )
                messages.success(request, f"{p.name} is now KSh {p.sell_price}.")
                return redirect("core:prices")
            except ValidationError as e:
                form.add_error(None, e.message)
    else:
        form = PriceChangeForm()

    products = Product.objects.filter(active=True).order_by("category", "name")
    history = PriceHistory.objects.select_related("product", "set_by").order_by(
        "-effective_from", "-id")[:30]

    return render(request, "core/prices.html", {
        "form": form, "products": products, "history": history,
    })


# ---------------------------------------------------------------- reports
@login_required
def reports(request):
    today = timezone.localdate()
    period = request.GET.get("period", "week")

    if period == "month":
        start = today.replace(day=1)
        label = f"This month ({today:%B %Y})"
    elif period == "30":
        start = today - timedelta(days=29)
        label = "Last 30 days"
    else:
        period = "week"
        start = today - timedelta(days=6)
        label = "Last 7 days"
    end = today
    rng = (start, end)

    # ---- sales
    sales_qs = Sale.objects.filter(shift__date__range=rng, status="completed")
    by_method = {
        r["payment_method"]: r["s"]
        for r in sales_qs.values("payment_method").annotate(s=Sum("total"))
    }
    cash = by_method.get("cash", 0)
    mpesa = by_method.get("mpesa", 0)
    credit = by_method.get("credit", 0)
    total_sales = cash + mpesa + credit

    # ---- costs
    expense_qs = Expense.objects.filter(shift__date__range=rng)
    total_expenses = expense_qs.aggregate(s=Sum("amount"))["s"] or 0
    expenses_by_cat = expense_qs.values("category").annotate(
        total=Sum("amount")).order_by("-total")

    feed_qs = FeedConsumption.objects.filter(shift__date__range=rng)
    total_feed = feed_qs.aggregate(s=Sum("amount"))["s"] or 0

    water_qs = WaterConsumption.objects.filter(
        Q(shift__date__range=rng)
        | Q(shift__isnull=True, created_at__date__range=rng)
    )
    total_water = water_qs.aggregate(s=Sum("amount"))["s"] or 0

    operating_profit = total_sales - total_expenses - total_feed - total_water

    # ---- losses
    loss_qs = Loss.objects.filter(shift__date__range=rng)
    total_losses = loss_qs.aggregate(s=Sum("value"))["s"] or 0
    cause_names = dict(Loss.CAUSE_CHOICES)
    losses_by_cause = [
        {"cause": cause_names.get(r["cause"], r["cause"]), "total": r["total"], "n": r["n"]}
        for r in loss_qs.values("cause").annotate(
            total=Sum("value"), n=Count("id")).order_by("-total")
    ]

    # ---- variances (the leaks)
    variance_qs = Variance.objects.filter(shift__date__range=rng)
    total_variance = variance_qs.aggregate(s=Sum("ksh_variance"))["s"] or 0
    kind_names = dict(Variance.KIND_CHOICES)
    variance_rows = [
        {"kind": kind_names.get(r["kind"], r["kind"]), "cause": r["cause"],
         "total": r["total"], "n": r["n"]}
        for r in variance_qs.values("kind", "cause").annotate(
            total=Sum("ksh_variance"), n=Count("id")).order_by("total")
    ]
    unexplained = sum(
        r["total"] for r in variance_rows if r["cause"] == "unexplained"
    )

    # ---- eggs
    egg_agg = EggCollection.objects.filter(shift__date__range=rng).aggregate(
        t=Sum("trays"), l=Sum("loose_pieces"))
    eggs_collected = (egg_agg["t"] or 0) * 30 + (egg_agg["l"] or 0)

    # ---- day by day
    sales_day = {r["shift__date"]: r["s"] for r in
                 sales_qs.values("shift__date").annotate(s=Sum("total"))}
    exp_day = {r["shift__date"]: r["s"] for r in
               expense_qs.values("shift__date").annotate(s=Sum("amount"))}
    feed_day = {r["shift__date"]: r["s"] for r in
                feed_qs.values("shift__date").annotate(s=Sum("amount"))}
    var_day = {r["shift__date"]: r["s"] for r in
               variance_qs.values("shift__date").annotate(s=Sum("ksh_variance"))}

    days = []
    d = start
    while d <= end:
        days.append({
            "date": d,
            "sales": sales_day.get(d, 0),
            "expenses": exp_day.get(d, 0),
            "feed": feed_day.get(d, 0),
            "variance": var_day.get(d, 0),
        })
        d += timedelta(days=1)
    days.reverse()  # newest first

    active_batch = services.get_active_batch()
    batch_info = services.batch_costs(active_batch) if active_batch else None
    lay = services.lay_rate(active_batch) if active_batch else None

    return render(request, "core/reports.html", {
        "period": period, "label": label, "start": start, "end": end,
        "cash": cash, "mpesa": mpesa, "credit": credit, "total_sales": total_sales,
        "total_expenses": total_expenses, "expenses_by_cat": expenses_by_cat,
        "total_feed": total_feed, "total_water": total_water,
        "operating_profit": operating_profit,
        "total_losses": total_losses, "losses_by_cause": losses_by_cause,
        "total_variance": total_variance, "variance_rows": variance_rows,
        "unexplained": unexplained,
        "eggs_collected": eggs_collected,
        "days": days,
        "active_batch": active_batch, "batch_info": batch_info, "lay": lay,
    })


# ---------------------------------------------------------------- daily summary
@login_required
def daily_summary(request):
    today = timezone.localdate()
    raw = request.GET.get("date")
    try:
        day = date.fromisoformat(raw) if raw else today
    except ValueError:
        day = today

    shifts = Shift.objects.filter(date=day).order_by("shift_type")
    closed_totals = shifts.filter(status="closed").aggregate(
        expected=Sum("expected_cash"), counted=Sum("counted_cash"),
        variance=Sum("cash_variance"),
    )

    # ---- sales
    all_sales = Sale.objects.filter(shift__date=day)
    done = all_sales.filter(status="completed")
    by_method = {
        r["payment_method"]: r["s"]
        for r in done.values("payment_method").annotate(s=Sum("total"))
    }
    cash = by_method.get("cash", 0)
    mpesa = by_method.get("mpesa", 0)
    credit = by_method.get("credit", 0)
    total_sales = cash + mpesa + credit

    reversed_qs = all_sales.filter(status="reversed")
    reversed_count = reversed_qs.count()
    reversed_total = reversed_qs.aggregate(s=Sum("total"))["s"] or 0

    items_sold = (
        SaleItem.objects.filter(sale__in=done)
        .values("product__name")
        .annotate(units=Sum("qty"), amount=Sum(F("qty") * F("unit_price")))
        .order_by("-amount")
    )

    # ---- costs
    expenses = Expense.objects.filter(shift__date=day).order_by("created_at")
    total_expenses = expenses.aggregate(s=Sum("amount"))["s"] or 0
    total_withdrawals = Withdrawal.objects.filter(shift__date=day).aggregate(
        s=Sum("amount"))["s"] or 0
    total_feed = FeedConsumption.objects.filter(shift__date=day).aggregate(
        s=Sum("amount"))["s"] or 0
    total_water = WaterConsumption.objects.filter(
        Q(shift__date=day) | Q(shift__isnull=True, created_at__date=day)
    ).aggregate(s=Sum("amount"))["s"] or 0
    profit = total_sales - total_expenses - total_feed - total_water

    # ---- other
    losses = Loss.objects.filter(shift__date=day).select_related("product")
    total_losses = losses.aggregate(s=Sum("value"))["s"] or 0
    egg_agg = EggCollection.objects.filter(shift__date=day).aggregate(
        t=Sum("trays"), l=Sum("loose_pieces"))
    eggs_collected = (egg_agg["t"] or 0) * 30 + (egg_agg["l"] or 0)

    credit_payments = CreditPayment.objects.filter(
        created_at__date=day).select_related("customer")
    credit_collected = credit_payments.aggregate(s=Sum("amount"))["s"] or 0

    variances = Variance.objects.filter(shift__date=day).select_related("batch")
    total_variance = variances.aggregate(s=Sum("ksh_variance"))["s"] or 0

    return render(request, "core/daily_summary.html", {
        "day": day, "is_today": day == today,
        "prev_day": day - timedelta(days=1),
        "next_day": day + timedelta(days=1),
        "shifts": shifts, "closed_totals": closed_totals,
        "cash": cash, "mpesa": mpesa, "credit": credit, "total_sales": total_sales,
        "reversed_count": reversed_count, "reversed_total": reversed_total,
        "items_sold": items_sold,
        "expenses": expenses, "total_expenses": total_expenses,
        "total_withdrawals": total_withdrawals,
        "total_feed": total_feed, "total_water": total_water, "profit": profit,
        "losses": losses, "total_losses": total_losses,
        "eggs_collected": eggs_collected,
        "credit_payments": credit_payments, "credit_collected": credit_collected,
        "variances": variances, "total_variance": total_variance,
    })


# ---------------------------------------------------------------- backups
@login_required
def backup_list(request):
    backups = services.list_backups()
    return render(request, "core/backup_list.html", {
        "backups": backups,
        "total_count": len(backups),
    })


@login_required
@require_POST
def create_backup_view(request):
    try:
        path = services.create_backup(auto=False)
        services.prune_backups()
        messages.success(request, f"Backup saved: {path.name}")
    except Exception as e:
        messages.error(request, f"Backup failed: {e}")
    return redirect("core:backup_list")


@login_required
def download_backup(request):
    try:
        path = services.create_backup(auto=False)
        services.prune_backups()
        return FileResponse(
            open(path, "rb"),
            as_attachment=True,
            filename=path.name,
        )
    except Exception as e:
        messages.error(request, f"Backup failed: {e}")
        return redirect("core:backup_list")


@login_required
def download_backup_file(request, filename):
    safe = (services.BACKUP_DIR / filename).resolve()
    if not str(safe).startswith(str(services.BACKUP_DIR.resolve())) or not safe.exists():
        messages.error(request, "Backup not found.")
        return redirect("core:backup_list")
    return FileResponse(open(safe, "rb"), as_attachment=True, filename=safe.name)