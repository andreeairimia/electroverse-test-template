"""Serializers shaping responses exactly as the mobile API contract expects."""

from rest_framework import serializers

from src.task.models import EVSE, Connector, Location


class CoordinatesSerializer(serializers.Serializer):
    lat = serializers.FloatField(source="latitude")
    lon = serializers.FloatField(source="longitude")


class ConnectorSerializer(serializers.ModelSerializer):
    class Meta:
        model = Connector
        fields = ["power", "standard"]


class EVSESerializer(serializers.ModelSerializer):
    connectors = ConnectorSerializer(many=True, read_only=True)

    class Meta:
        model = EVSE
        fields = ["physical_identifier", "status", "connectors"]


class LocationSummarySerializer(serializers.ModelSerializer):
    coordinates = CoordinatesSerializer(source="*")
    operator_reference = serializers.CharField(source="operator.reference")
    country_reference = serializers.CharField(source="country.reference")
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
    operator_reference = serializers.CharField(source="operator.reference")
    country_reference = serializers.CharField(source="country.reference")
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
