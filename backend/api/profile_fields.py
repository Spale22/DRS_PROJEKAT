"""Shared wire fields for a complete registration or a partial profile edit."""

from datetime import date
import re

from marshmallow import Schema, fields, post_load, pre_load, validate, validates
from marshmallow import ValidationError as SchemaValidationError

from backend.services.errors import ValidationError


class ProfileFields(Schema):
    first_name = fields.String(required=True)
    last_name = fields.String(required=True)
    email = fields.String(required=True)
    birth_date = fields.String(required=True)
    gender = fields.String(required=True)
    country = fields.String(required=True)
    street = fields.String(required=True)
    street_number = fields.String(required=True)

    invalid_payload = "Podaci profila nisu ispravni."
    invalid_date = "Unesite ispravan datum YYYY-MM-DD."

    @pre_load
    def normalize_email_input(self, data, **_kwargs):
        if isinstance(data, dict) and isinstance(data.get("email"), str):
            return {**data, "email": data["email"].strip().lower()}
        return data

    @validates("email")
    def validate_email(self, value, **_kwargs):
        try:
            validate.Email()(value)
        except SchemaValidationError:
            if not self.partial:
                raise
            raise ValidationError(
                self.invalid_payload, {"email": "Unesite ispravnu imejl adresu."}
            ) from None

    @post_load
    def parse_birth_date(self, data, **_kwargs):
        if "birth_date" not in data:
            return data
        value = data["birth_date"]
        try:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                raise ValueError
            data["birth_date"] = date.fromisoformat(value)
        except ValueError:
            raise ValidationError(
                self.invalid_payload, {"birth_date": self.invalid_date}
            ) from None
        return data
