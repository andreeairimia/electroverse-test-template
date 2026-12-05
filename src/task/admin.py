from django.contrib import admin
from django.db.models import Count

from src.task.models import EVSE, Connector, Country, Location, Operator


class ConnectorInline(admin.TabularInline):
    model = Connector
    extra = 0


class EVSEInline(admin.TabularInline):
    model = EVSE
    extra = 0
    show_change_link = True


@admin.register(Operator)
class OperatorAdmin(admin.ModelAdmin):
    list_display = ("reference", "location_count")
    search_fields = ("reference",)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_n=Count("locations"))

    @admin.display(ordering="_n", description="Locations")
    def location_count(self, obj):
        return obj._n


@admin.register(Country)
class CountryAdmin(OperatorAdmin):
    list_display = ("reference", "location_count")
    search_fields = ("reference",)


@admin.register(Location)
class LocationAdmin(admin.ModelAdmin):
    list_display = (
        "external_id",
        "postal_code",
        "operator",
        "country",
        "created_at",
        "updated_at",
    )
    list_filter = ("country", "operator")
    search_fields = ("external_id", "postal_code")
    inlines = [EVSEInline]


@admin.register(EVSE)
class EVSEAdmin(admin.ModelAdmin):
    list_display = ("uid", "physical_identifier", "location", "status")
    list_filter = ("status",)
    search_fields = ("uid", "physical_identifier")
    inlines = [ConnectorInline]


@admin.register(Connector)
class ConnectorAdmin(admin.ModelAdmin):
    list_display = ("standard", "power", "evse")
    list_filter = ("standard",)
