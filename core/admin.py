from django.contrib import admin

from .models import (
    Product, PriceHistory,
    Batch,
    Shift, Dip, DipLine,
    EggCollection,
    Sale, SaleItem,
    FeedConsumption, WaterConsumption,
    Loss,
    Expense, Withdrawal,
    Customer, CreditPayment,
    Variance,
)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("sku", "name", "category", "unit", "pack_size",
                    "cost_price", "sell_price", "active")
    list_filter = ("category", "active")
    search_fields = ("sku", "name")


@admin.register(PriceHistory)
class PriceHistoryAdmin(admin.ModelAdmin):
    list_display = ("product", "price", "effective_from", "reason", "set_by")
    list_filter = ("product",)


@admin.register(Batch)
class BatchAdmin(admin.ModelAdmin):
    list_display = ("code", "type", "arrival_date", "initial_qty", "current_qty",
                    "purchase_cost", "status", "closed_at")
    list_filter = ("type", "status")
    search_fields = ("code", "supplier")
    readonly_fields = ("closed_at", "final_cost_per_egg", "final_cost_per_bird")


class DipLineInline(admin.TabularInline):
    model = DipLine
    extra = 0


@admin.register(Dip)
class DipAdmin(admin.ModelAdmin):
    list_display = ("shift", "kind", "created_at")
    list_filter = ("kind",)
    inlines = [DipLineInline]


@admin.register(EggCollection)
class EggCollectionAdmin(admin.ModelAdmin):
    list_display = ("batch", "shift", "trays", "loose_pieces", "total_pieces", "created_at")
    list_filter = ("batch",)


class SaleItemInline(admin.TabularInline):
    model = SaleItem
    extra = 0


@admin.register(Sale)
class SaleAdmin(admin.ModelAdmin):
    list_display = ("receipt_no", "shift", "payment_method", "total", "status", "created_at")
    list_filter = ("payment_method", "status")
    search_fields = ("receipt_no",)
    inlines = [SaleItemInline]


@admin.register(FeedConsumption)
class FeedConsumptionAdmin(admin.ModelAdmin):
    list_display = ("batch", "product", "qty_kg", "unit_cost", "amount", "created_at")
    list_filter = ("batch", "product")


@admin.register(WaterConsumption)
class WaterConsumptionAdmin(admin.ModelAdmin):
    list_display = ("batch", "amount", "source", "period_month", "created_at")
    list_filter = ("source",)


@admin.register(Loss)
class LossAdmin(admin.ModelAdmin):
    list_display = ("cause", "product", "batch", "qty", "value", "shift", "created_at")
    list_filter = ("cause",)


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ("category", "amount", "paid_method", "batch", "shift", "created_at")
    list_filter = ("category", "paid_method")


@admin.register(Withdrawal)
class WithdrawalAdmin(admin.ModelAdmin):
    list_display = ("amount", "shift", "note", "created_at")


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("name", "phone", "credit_limit", "balance", "over_limit")
    search_fields = ("name", "phone")


@admin.register(CreditPayment)
class CreditPaymentAdmin(admin.ModelAdmin):
    list_display = ("customer", "amount", "method", "created_at")


@admin.register(Variance)
class VarianceAdmin(admin.ModelAdmin):
    list_display = ("kind", "ksh_variance", "qty_variance", "cause", "shift", "created_at")
    list_filter = ("kind", "cause")


admin.site.site_header = "Poultry Counter — Admin"
admin.site.site_title = "Poultry Counter"
admin.site.index_title = "Allan's Poultry Counter"