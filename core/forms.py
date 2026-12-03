"""Poultry Counter — forms. Owner: Allan"""

from django import forms

from .models import Batch, Product, Customer


class BootstrapMixin:
    """Gives every field a Bootstrap look (form-control / form-select)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                css = "form-check-input"
            elif isinstance(widget, forms.Select):
                css = "form-select"
            else:
                css = "form-control"
            widget.attrs["class"] = (widget.attrs.get("class", "") + " " + css).strip()


class OpenShiftForm(BootstrapMixin, forms.Form):
    SHIFT_CHOICES = [("AM", "AM (morning)"), ("PM", "PM (afternoon)")]

    date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    shift_type = forms.ChoiceField(choices=SHIFT_CHOICES)
    opening_cash = forms.IntegerField(min_value=0)
    egg_trays = forms.IntegerField(min_value=0, initial=0, required=False)
    egg_loose = forms.IntegerField(min_value=0, initial=0, required=False)
    feed_bags = forms.IntegerField(min_value=0, initial=0, required=False)
    bird_count = forms.IntegerField(min_value=0, initial=0, required=False)


class SaleForm(BootstrapMixin, forms.Form):
    PAYMENT_CHOICES = [("cash", "Cash"), ("mpesa", "M-Pesa"), ("credit", "Credit")]

    product = forms.ModelChoiceField(queryset=Product.objects.filter(active=True))
    qty = forms.IntegerField(min_value=1)
    unit_price = forms.IntegerField(min_value=0)
    payment_method = forms.ChoiceField(choices=PAYMENT_CHOICES, initial="cash")
    customer = forms.ModelChoiceField(
        queryset=Customer.objects.all(), required=False, empty_label="— none —"
    )


class EggCollectionForm(BootstrapMixin, forms.Form):
    trays = forms.IntegerField(min_value=0, initial=0, required=False)
    loose_pieces = forms.IntegerField(min_value=0, initial=0, required=False)


class FeedForm(BootstrapMixin, forms.Form):
    product = forms.ModelChoiceField(queryset=Product.objects.filter(category="feed", active=True))
    qty_kg = forms.IntegerField(min_value=1, help_text="Whole kg only.")
    note = forms.CharField(max_length=255, required=False)


class WaterForm(BootstrapMixin, forms.Form):
    SOURCE_CHOICES = [
        ("daily_meter", "Daily meter"),
        ("monthly_bill", "Monthly bill"),
        ("estimate", "Estimate"),
    ]
    amount = forms.IntegerField(min_value=0)
    source = forms.ChoiceField(choices=SOURCE_CHOICES, initial="monthly_bill")
    period_month = forms.CharField(max_length=7, required=False,
                                   help_text="YYYY-MM (for monthly bill)")
    note = forms.CharField(max_length=255, required=False)


class LossForm(BootstrapMixin, forms.Form):
    CAUSE_CHOICES = [
        ("mortality", "Mortality"),
        ("breakage", "Breakage"),
        ("spoilage", "Spoilage"),
        ("feed_waste", "Feed waste"),
        ("home_use", "Home use / gift"),
        ("theft", "Theft"),
        ("other", "Other"),
    ]
    product = forms.ModelChoiceField(queryset=Product.objects.filter(active=True))
    cause = forms.ChoiceField(choices=CAUSE_CHOICES)
    qty = forms.IntegerField(min_value=1)
    note = forms.CharField(max_length=255, required=False)


class ExpenseForm(BootstrapMixin, forms.Form):
    category = forms.CharField(max_length=64,
                               help_text="rent / wages / transport / vet / bedding / etc.")
    amount = forms.IntegerField(min_value=1)
    paid_method = forms.ChoiceField(
        choices=[("cash", "Cash"), ("mpesa", "M-Pesa")], initial="cash"
    )
    note = forms.CharField(max_length=255, required=False)


class WithdrawalForm(BootstrapMixin, forms.Form):
    amount = forms.IntegerField(min_value=1)
    note = forms.CharField(max_length=255, required=False)


class CloseShiftForm(BootstrapMixin, forms.Form):
    counted_cash = forms.IntegerField(min_value=0)
    counted_mpesa = forms.IntegerField(min_value=0)
    egg_trays = forms.IntegerField(min_value=0, initial=0, required=False)
    egg_loose = forms.IntegerField(min_value=0, initial=0, required=False)
    feed_bags = forms.IntegerField(min_value=0, initial=0, required=False)
    bird_count = forms.IntegerField(min_value=0, initial=0, required=False)
    cash_cause = forms.ChoiceField(required=False, choices=[
        ("unexplained", "Unexplained"),
        ("miscount", "Miscount"),
        ("owner_draw", "Owner draw not recorded"),
        ("theft", "Suspected theft"),
        ("other", "Other"),
    ], initial="miscount")
    cash_note = forms.CharField(max_length=255, required=False)


class NewBatchForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Batch
        fields = [
            "code", "type", "arrival_date", "age_at_arrival_weeks",
            "initial_qty", "supplier", "purchase_cost", "pen", "notes",
        ]
        widgets = {
            "arrival_date": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }

    def clean_code(self):
        code = self.cleaned_data["code"].strip().upper()
        if Batch.objects.filter(code=code).exists():
            raise forms.ValidationError("That batch code already exists.")
        return code


class PriceChangeForm(BootstrapMixin, forms.Form):
    product = forms.ModelChoiceField(queryset=Product.objects.filter(active=True))
    new_sell_price = forms.IntegerField(min_value=0, label="New selling price (KSh)")
    reason = forms.CharField(max_length=255)


class CustomerForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Customer
        fields = ["name", "phone", "credit_limit"]
        help_texts = {"credit_limit": "Most this customer may owe (KSh). 0 = no limit."}


class CreditPaymentForm(BootstrapMixin, forms.Form):
    amount = forms.IntegerField(min_value=1, label="Amount paid (KSh)")
    method = forms.ChoiceField(
        choices=[("cash", "Cash"), ("mpesa", "M-Pesa")], initial="cash"
    )