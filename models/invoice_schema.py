"""Pydantic schemas for Gemini output and edited invoice data."""
from datetime import date
from decimal import Decimal
import math
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class VendorDetails(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    name: Optional[str] = None
    address: Optional[str] = None
    email: Optional[str] = None
    tax_id: Optional[str] = None


class InvoiceLineItem(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    description: Optional[str] = None
    quantity: Optional[Decimal] = None
    unit_price: Optional[Decimal] = None
    tax_percentage: Optional[Decimal] = None
    line_total: Optional[Decimal] = None

    @field_validator("quantity", "unit_price", "tax_percentage", "line_total")
    @classmethod
    def finite_line_values(cls, value):
        if value is not None and not value.is_finite():
            raise ValueError("Line item numbers must be finite")
        return value


class FinancialInformation(BaseModel):
    model_config = ConfigDict(extra="ignore")
    subtotal: Optional[Decimal] = None
    tax_amount: Optional[Decimal] = None
    discount: Optional[Decimal] = None
    grand_total: Optional[Decimal] = None

    @field_validator("subtotal", "tax_amount", "discount", "grand_total")
    @classmethod
    def finite_money(cls, value):
        if value is not None and not value.is_finite():
            raise ValueError("Financial values must be finite")
        return value


class InvoiceExtraction(BaseModel):
    """Normalized extraction contract used by both AI and UI editing."""
    model_config = ConfigDict(extra="ignore")
    vendor: VendorDetails = Field(default_factory=VendorDetails)
    invoice_number: Optional[str] = None
    invoice_date: Optional[date] = None
    due_date: Optional[date] = None
    purchase_order: Optional[str] = None
    currency: Optional[str] = None
    line_items: list[InvoiceLineItem] = Field(default_factory=list)
    financial: FinancialInformation = Field(default_factory=FinancialInformation)
    payment_terms: Optional[str] = None
    bank_details: Optional[str] = None
    missing_fields: list[str] = Field(default_factory=list)
    uncertain_fields: list[str] = Field(default_factory=list)
    extraction_confidence: Optional[float] = Field(default=None, ge=0, le=1)
    field_confidence: dict[str, float] = Field(default_factory=dict)

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value):
        return value.strip().upper() if value else None

    @field_validator("extraction_confidence")
    @classmethod
    def finite_confidence(cls, value):
        if value is not None and not math.isfinite(value):
            raise ValueError("Confidence must be finite")
        return value

    @field_validator("field_confidence")
    @classmethod
    def finite_field_confidence(cls, values):
        if any(not math.isfinite(score) or score < 0 or score > 1 for score in values.values()):
            raise ValueError("Field confidence values must be between 0 and 1")
        return values

