from werkzeug.security import generate_password_hash

from models import (
    BulkRequirement,
    DeliveryJob,
    Order,
    ProcessorProfile,
    Product,
    RequirementProposal,
    TransporterProfile,
    User,
    WasteListing,
    db,
)

DEMO_PASSWORD = "Demo123!"
USERS = [
    ("Kavitha R.", "farmer@cwe.demo", "farmer", "Vellore, Tamil Nadu", "9876501001"),
    ("Arun Kumar", "processor@cwe.demo", "processor", "Ranipet, Tamil Nadu", "9876501002"),
    ("Meena Fibre Works", "maker@cwe.demo", "manufacturer", "Gudiyatham, Tamil Nadu", "9876501003"),
    ("Ravi S.", "buyer@cwe.demo", "buyer", "Katpadi, Tamil Nadu", "9876501004"),
    ("Suresh Biomass", "biomass@cwe.demo", "processor", "Ranipet, Tamil Nadu", "9876501005"),
]


def seed_phase5_6():
    admin = User.query.filter_by(email="admin@cwe.demo").first()
    if admin is None:
        admin = User(
            name="CWE Administrator",
            email="admin@cwe.demo",
            role="admin",
            location="Vellore, Tamil Nadu",
            password_hash=generate_password_hash(DEMO_PASSWORD),
        )
        db.session.add(admin)

    transporter = User.query.filter_by(email="transporter@cwe.demo").first()
    if transporter is None:
        transporter = User(
            name="Vellore Agro Logistics",
            email="transporter@cwe.demo",
            role="transporter",
            location="Vellore, Tamil Nadu",
            phone="9876501006",
            password_hash=generate_password_hash(DEMO_PASSWORD),
        )
        db.session.add(transporter)
    db.session.flush()

    if TransporterProfile.query.filter_by(user_id=transporter.id).first() is None:
        db.session.add(
            TransporterProfile(
                user_id=transporter.id,
                vehicle_type="Mini Pickup Truck (2.5T)",
                max_load_tonnes=2.5,
                service_area="Vellore, Katpadi, Ranipet",
                rate_per_km=18,
                is_available=True,
            )
        )

    processor = User.query.filter_by(email="processor@cwe.demo").first()
    if processor:
        processor.is_verified = True

    if DeliveryJob.query.count() == 0:
        buyer = User.query.filter_by(email="buyer@cwe.demo").first()
        farmer = User.query.filter_by(email="farmer@cwe.demo").first()
        if buyer and farmer:
            order = Order(
                buyer_id=buyer.id,
                seller_id=farmer.id,
                item_title="Demo pickup — Rice Straw",
                order_type="raw_waste",
                quantity_display="300 kg",
                total_amount=540,
                status="pickup_scheduled",
                payment_status="escrow_held",
            )
            db.session.add(order)
            db.session.flush()
            db.session.add(
                DeliveryJob(
                    order_id=order.id,
                    pickup_location=farmer.location,
                    drop_location=buyer.location,
                    status="open_for_pickup",
                )
            )

    db.session.commit()


def seed_phase1_4():
    users = {}
    for name, email, role, location, phone in USERS:
        user = User.query.filter_by(email=email).first()
        if user is None:
            user = User(
                name=name,
                email=email,
                role=role,
                location=location,
                phone=phone,
                password_hash=generate_password_hash(DEMO_PASSWORD),
            )
            db.session.add(user)
        users[email] = user
    db.session.flush()

    farmer = users["farmer@cwe.demo"]
    processor = users["processor@cwe.demo"]
    manufacturer = users["maker@cwe.demo"]
    buyer = users["buyer@cwe.demo"]
    biomass = users["biomass@cwe.demo"]

    if WasteListing.query.count() == 0:
        samples = [
            ("Banana Pseudostem", "Crop Residues", 500, 2.50, "Fresh", "Vellore, Tamil Nadu", "Fresh banana stems collected after harvest; suitable for fibre extraction and compost."),
            ("Coconut Husks", "Plantation Waste", 1200, 3.00, "Dry", "Gudiyatham, Tamil Nadu", "Clean, sun-dried coconut husks ready for coir processing."),
            ("Rice Straw", "Crop Residues", 2000, 1.80, "Dry", "Katpadi, Tamil Nadu", "Baled paddy straw from the latest harvest. Bulk pickup preferred."),
            ("Sugarcane Bagasse", "Agro-Processing Waste", 800, 2.20, "Semi-dry", "Arcot, Tamil Nadu", "Fresh mill bagasse suitable for biofuel, paper pulp, or compost."),
            ("Cattle Manure", "Animal Waste", 1000, 1.20, "Semi-dry", "Vaniyambadi, Tamil Nadu", "Well-aged farmyard manure, ideal for composting and soil enrichment."),
            ("Market Vegetable Waste", "Fruit & Vegetable Waste", 300, 0.80, "Fresh", "Vellore, Tamil Nadu", "Segregated unsold vegetable trimmings collected from the local market."),
        ]
        db.session.add_all([
            WasteListing(
                seller_id=farmer.id,
                title=title,
                category=category,
                quantity_kg=quantity,
                price_per_kg=price,
                condition=condition,
                location=location,
                description=description,
            )
            for title, category, quantity, price, condition, location, description in samples
        ])

    if Product.query.count() == 0:
        samples = [
            ("EcoGrow Coir Peat", "Coconut Husk", 180, "per bag", 75, "Washed and buffered coir peat for nurseries and home gardens."),
            ("Banana Fibre Yarn", "Banana Pseudostem", 320, "per kg", 40, "Naturally strong banana fibre yarn for craft and textile makers."),
            ("Organic Vermicompost", "Cattle Manure & crop waste", 12, "per kg", 500, "Farm-made, screened vermicompost to improve soil health."),
            ("Rice Husk Biochar", "Rice Husk", 28, "per kg", 250, "Low-smoke biochar for soil conditioning and carbon storage."),
        ]
        db.session.add_all([
            Product(
                manufacturer_id=manufacturer.id,
                name=name,
                source_waste=source,
                price=price,
                unit=unit,
                stock_qty=stock,
                description=description,
            )
            for name, source, price, unit, stock, description in samples
        ])

    profile_samples = [
        (processor, "Vellore Banana Fibre Works", "Banana Pseudostem, Rice Straw", 18, 500, "Mechanical fibre extraction, natural drying", "Banana fibre yarn, woven mats", True, "Vellore, Tamil Nadu"),
        (manufacturer, "Katpadi Coir & Growing Media", "Coconut Husk, Coconut Coir", 35, 1000, "Coir defibering, washing, buffering and block pressing", "Coir peat blocks, growing media", True, "Katpadi, Tamil Nadu"),
        (biomass, "Ranipet Green Biomass", "Rice Husk, Sugarcane Bagasse, Crop Residues", 60, 2000, "Biomass drying, grinding and briquetting", "Agricultural biomass briquettes", False, "Ranipet, Tamil Nadu"),
    ]
    for user, company, materials, capacity, minimum, technology, products, services, location in profile_samples:
        if ProcessorProfile.query.filter_by(user_id=user.id).first() is None:
            db.session.add(ProcessorProfile(
                user_id=user.id,
                company_name=company,
                materials_required=materials,
                monthly_capacity_tonnes=capacity,
                min_purchase_kg=minimum,
                processing_technology=technology,
                products_manufactured=products,
                offers_processing_service=services,
                location=location,
            ))

    requirement_samples = [
        (biomass, "10 tonnes of Rice Husk each month", "Agro-Processing Waste", 10, 4.5, 100, "Vellore, Tamil Nadu", "Clean, dry rice husk for our biomass briquette line."),
        (processor, "5 tonnes of Banana Pseudostem", "Crop Residues", 5, 3.5, 75, "Vellore, Tamil Nadu", "Freshly harvested pseudostem for mechanical fibre extraction."),
        (manufacturer, "8 tonnes of Coconut Husk per month", "Plantation Waste", 8, 5, 100, "Katpadi, Tamil Nadu", "Dry, clean husks for coir processing."),
    ]
    requirement_map = {}
    for owner, title, category, quantity, price, radius, location, details in requirement_samples:
        requirement = BulkRequirement.query.filter_by(title=title).first()
        if requirement is None:
            requirement = BulkRequirement(
                buyer_id=owner.id,
                title=title,
                waste_category=category,
                quantity_tonnes=quantity,
                frequency="Monthly",
                max_price_per_kg=price,
                preferred_radius_km=radius,
                location=location,
                details=details,
            )
            db.session.add(requirement)
        requirement_map[title] = requirement
    db.session.flush()

    proposals = [
        ("5 tonnes of Banana Pseudostem", 2.5, 3.0, "Fresh stems available from this week's harvest."),
        ("10 tonnes of Rice Husk each month", 4, 4.0, "Dry rice husk available from a nearby mill."),
    ]
    for title, quantity, price, message in proposals:
        requirement = requirement_map[title]
        if not RequirementProposal.query.filter_by(
            requirement_id=requirement.id, supplier_id=farmer.id
        ).first():
            db.session.add(RequirementProposal(
                requirement_id=requirement.id,
                supplier_id=farmer.id,
                offered_qty_tonnes=quantity,
                price_per_kg=price,
                message=message,
            ))

    if Order.query.filter_by(item_title="Banana Pseudostem").first() is None:
        db.session.add(Order(
            buyer_id=buyer.id,
            seller_id=farmer.id,
            item_title="Banana Pseudostem",
            order_type="raw_waste",
            quantity_display="250 kg",
            total_amount=625,
            status="confirmed",
        ))
    db.session.commit()


def seed_all():
    seed_phase1_4()
    seed_phase5_6()


def main():
    from app import app

    with app.app_context():
        db.create_all()
        seed_all()
    print("\nCrop Waste Exchange demo accounts (password for all: Demo123!)")
    for name, email, role, _location, _phone in USERS:
        print(f"  {role.title():14} {email}")
    print("  Admin          admin@cwe.demo")
    print("  Transporter    transporter@cwe.demo")
    print("\nExisting data preserved. Start the app with: flask --app app run")


if __name__ == "__main__":
    main()
