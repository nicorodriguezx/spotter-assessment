from datetime import datetime

from rest_framework import serializers

INTERVAL_CHOICES = (10, 25, 50)


class PlanSerializer(serializers.Serializer):
    origin = serializers.CharField(max_length=200, trim_whitespace=True)
    destination = serializers.CharField(max_length=200, trim_whitespace=True)
    departure = serializers.CharField()
    load_lb = serializers.FloatField(min_value=0)
    interval_miles = serializers.IntegerField(required=False, default=25)

    def validate_origin(self, value: str) -> str:
        if len(value.strip()) < 2:
            raise serializers.ValidationError("Enter a city and state.")
        return value.strip()

    def validate_destination(self, value: str) -> str:
        if len(value.strip()) < 2:
            raise serializers.ValidationError("Enter a city and state.")
        return value.strip()

    def validate_departure(self, value: str) -> datetime:
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError as exc:
            raise serializers.ValidationError(
                "Use an ISO 8601 datetime with a timezone offset, such as 2026-12-05T08:00:00-06:00."
            ) from exc
        if parsed.tzinfo is None:
            raise serializers.ValidationError(
                "Departure must include a timezone offset, such as 2026-12-05T08:00:00-06:00."
            )
        return parsed

    def validate_interval_miles(self, value: int) -> int:
        if value not in INTERVAL_CHOICES:
            raise serializers.ValidationError("Interval must be 10, 25, or 50 miles.")
        return value
