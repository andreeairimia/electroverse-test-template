from django.contrib import admin

from src.task.models import EVSE, Connector, Location


class ConnectorInline(admin.TabularInline):
    model = Connector
    extra = 0


class EVSEInline(admin.TabularInline):
    model = EVSE
    extra = 0


@admin.register(Location)
class LocationAdmin(admin.ModelAdmin):
    list_display = (
        "external_id",
        "name",
        "city",
        "postal_code",
        "country_reference",
        "operator_reference",
    )
    list_filter = ("country_reference", "operator_reference")
    search_fields = ("external_id", "name", "postal_code", "address")
    inlines = [EVSEInline]


@admin.register(EVSE)
class EVSEAdmin(admin.ModelAdmin):
    list_display = ("uid", "physical_identifier", "location", "status")
    list_filter = ("status",)
    search_fields = ("uid", "physical_identifier")
    inlines = [ConnectorInline]


@admin.register(Connector)
class ConnectorAdmin(admin.ModelAdmin):
    list_display = ("standard", "power_kw", "position", "evse")
    list_filter = ("standard",)
