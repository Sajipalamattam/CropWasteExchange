from datetime import datetime, timezone

from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

WASTE_CATEGORIES = [
    "Crop Residues",
    "Plantation Waste",
    "Fruit & Vegetable Waste",
    "Animal Waste",
    "Agro-Processing Waste",
    "Horticultural Residues",
    "Agricultural Plastics",
]


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(30), nullable=False)
    location = db.Column(db.String(160), default="")
    phone = db.Column(db.String(40), default="")
    is_verified = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    waste_listings = db.relationship(
        "WasteListing", back_populates="seller", cascade="all, delete-orphan"
    )
    products = db.relationship(
        "Product", back_populates="manufacturer", cascade="all, delete-orphan"
    )
    enquiries = db.relationship(
        "Enquiry", back_populates="buyer", cascade="all, delete-orphan"
    )


class WasteListing(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    seller_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    title = db.Column(db.String(160), nullable=False)
    category = db.Column(db.String(80), nullable=False)
    quantity_kg = db.Column(db.Float, nullable=False)
    price_per_kg = db.Column(db.Float, nullable=False)
    condition = db.Column(db.String(40), nullable=False)
    location = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text, default="")
    image_filename = db.Column(db.String(255))
    status = db.Column(db.String(20), default="available", nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    seller = db.relationship("User", back_populates="waste_listings")
    enquiries = db.relationship(
        "Enquiry", back_populates="listing", cascade="all, delete-orphan"
    )


class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    manufacturer_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    name = db.Column(db.String(160), nullable=False)
    source_waste = db.Column(db.String(160), nullable=False)
    price = db.Column(db.Float, nullable=False)
    unit = db.Column(db.String(40), nullable=False)
    stock_qty = db.Column(db.Float, nullable=False, default=0)
    description = db.Column(db.Text, default="")
    image_filename = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    manufacturer = db.relationship("User", back_populates="products")


class Enquiry(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column(db.Integer, db.ForeignKey("waste_listing.id"), nullable=False)
    buyer_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    requested_qty_kg = db.Column(db.Float, nullable=False)
    message = db.Column(db.Text, default="")
    status = db.Column(db.String(20), default="pending", nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    listing = db.relationship("WasteListing", back_populates="enquiries")
    buyer = db.relationship("User", back_populates="enquiries")


class ProcessorProfile(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), unique=True, nullable=False)
    company_name = db.Column(db.String(160), nullable=False)
    materials_required = db.Column(db.Text, nullable=False)
    monthly_capacity_tonnes = db.Column(db.Float, nullable=False)
    min_purchase_kg = db.Column(db.Float, nullable=False)
    processing_technology = db.Column(db.Text, nullable=False)
    products_manufactured = db.Column(db.Text, nullable=False)
    offers_processing_service = db.Column(db.Boolean, nullable=False, default=False)
    location = db.Column(db.String(160), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    user = db.relationship("User", backref=db.backref("processor_profile", uselist=False))


class BulkRequirement(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    buyer_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    title = db.Column(db.String(180), nullable=False)
    waste_category = db.Column(db.String(80), nullable=False)
    quantity_tonnes = db.Column(db.Float, nullable=False)
    frequency = db.Column(db.String(20), nullable=False)
    max_price_per_kg = db.Column(db.Float, nullable=False)
    preferred_radius_km = db.Column(db.Float, nullable=False)
    location = db.Column(db.String(160), nullable=False)
    details = db.Column(db.Text, default="")
    status = db.Column(db.String(20), nullable=False, default="open")
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    buyer = db.relationship("User", backref="bulk_requirements")
    proposals = db.relationship(
        "RequirementProposal", back_populates="requirement", cascade="all, delete-orphan"
    )


class RequirementProposal(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    requirement_id = db.Column(db.Integer, db.ForeignKey("bulk_requirement.id"), nullable=False)
    supplier_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    offered_qty_tonnes = db.Column(db.Float, nullable=False)
    price_per_kg = db.Column(db.Float, nullable=False)
    message = db.Column(db.Text, default="")
    status = db.Column(db.String(20), nullable=False, default="pending")
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    requirement = db.relationship("BulkRequirement", back_populates="proposals")
    supplier = db.relationship("User", backref="requirement_proposals")


class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    buyer_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    seller_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    item_title = db.Column(db.String(180), nullable=False)
    order_type = db.Column(db.String(30), nullable=False)
    quantity_display = db.Column(db.String(80), nullable=False)
    total_amount = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(30), nullable=False, default="confirmed")
    payment_status = db.Column(db.String(30), nullable=False, default="unpaid")
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    buyer = db.relationship("User", foreign_keys=[buyer_id], backref="purchase_orders")
    seller = db.relationship("User", foreign_keys=[seller_id], backref="sales_orders")


class TransporterProfile(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), unique=True, nullable=False)
    vehicle_type = db.Column(db.String(120), nullable=False)
    max_load_tonnes = db.Column(db.Float, nullable=False)
    service_area = db.Column(db.String(255), nullable=False)
    rate_per_km = db.Column(db.Float, nullable=False)
    is_available = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    user = db.relationship("User", backref=db.backref("transporter_profile", uselist=False))


class DeliveryJob(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), unique=True, nullable=False)
    transporter_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    pickup_location = db.Column(db.String(160), nullable=False)
    drop_location = db.Column(db.String(160), nullable=False)
    estimated_fee = db.Column(db.Float, nullable=True)
    status = db.Column(db.String(30), nullable=False, default="open_for_pickup")
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    order = db.relationship("Order", backref=db.backref("delivery_job", uselist=False))
    transporter = db.relationship("User", backref="delivery_jobs")
