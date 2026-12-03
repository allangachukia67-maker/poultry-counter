from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),

    # shift
    path("shift/open/", views.open_shift, name="open_shift"),
    path("shift/close/", views.close_shift, name="close_shift"),

    # operations
    path("sell/", views.sell, name="sell"),
    path("sell/<int:sale_id>/reverse/", views.reverse_sale, name="reverse_sale"),
    path("collection/", views.collection, name="collection"),
    path("feed/", views.feed, name="feed"),
    path("water/", views.water, name="water"),
    path("loss/", views.loss, name="loss"),
    path("expense/", views.expense, name="expense"),
    path("withdrawal/", views.withdrawal, name="withdrawal"),

    # batches
    path("batches/", views.batch_list, name="batch_list"),
    path("batches/new/", views.new_batch, name="new_batch"),
    path("batches/<int:batch_id>/", views.batch_detail, name="batch_detail"),
    path("batches/<int:batch_id>/close/", views.close_batch_view, name="close_batch"),
    path("batches/<int:batch_id>/delete/", views.delete_batch_view, name="delete_batch"),

    # customers & credit
    path("customers/", views.customers, name="customers"),
    path("customers/<int:customer_id>/", views.customer_detail, name="customer_detail"),

    # prices
    path("prices/", views.prices, name="prices"),

    # reports & summary
    path("reports/", views.reports, name="reports"),
    path("daily-summary/", views.daily_summary, name="daily_summary"),

    # backups
    path("backups/", views.backup_list, name="backup_list"),
    path("backups/create/", views.create_backup_view, name="create_backup"),
    path("backups/download/", views.download_backup, name="download_backup"),
    path("backups/<str:filename>/download/", views.download_backup_file, name="download_backup_file"),
]