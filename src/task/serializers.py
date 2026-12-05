"""Serializers shaping responses exactly as the mobile API contract expects."""

from rest_framework import serializers

from src.task.models import EVSE, Connector, Location


class CoordinatesSerializer(serializers.Serializer):
    lat = serializers.FloatField(source="latitude")
    lon = serializers.FloatField(source="longitude")


class ConnectorSerializer(serializers.ModelSerializer):
    power = serializers.SerializerMethodField()

    class Meta:
        model = Connector
        fields = ["power", "standard"]

    def get_power(self, obj: Connector) -> int:
        """Power in whole kW, as required by the contract."""
        return int(round(obj.power_kw))


class EVSESerializer(serializers.ModelSerializer):
    connectors = ConnectorSerializer(many=True, read_only=True)

    class Meta:
        model = EVSE
        fields = ["physical_identifier", "status", "connectors"]


class LocationSummarySerializer(serializers.ModelSerializer):
    coordinates = CoordinatesSerializer(source="*")
    number_of_evses = serializers.IntegerField()

    class Meta:
        model = Location
        fields = [
            "coordinates",
            "operator_reference",
            "country_reference",
            "postal_code",
            "number_of_evses",
        ]


class LocationDetailSerializer(serializers.ModelSerializer):
    coordinates = CoordinatesSerializer(source="*")
    evses = EVSESerializer(many=True, read_only=True)

    class Meta:
        model = Location
        fields = [
            "coordinates",
            "operator_reference",
            "country_reference",
            "postal_code",
            "evses",
        ]
