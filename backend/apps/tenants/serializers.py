from rest_framework import serializers

from .models import Company, Establishment


class CompanySerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)

    class Meta:
        model = Company
        fields = [
            "id", "name", "legal_name", "registration_number", "country_code",
            "payroll_currency_code", "default_language_code", "timezone", "status",
        ]
        read_only_fields = fields


class EstablishmentSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)

    class Meta:
        model = Establishment
        fields = ["id", "code", "name", "country_code", "timezone", "address", "city", "status"]
        read_only_fields = ["id", "status"]
