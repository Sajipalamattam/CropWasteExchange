import io
import os
import uuid
import math
from functools import wraps
from pathlib import Path
from types import SimpleNamespace

from dotenv import load_dotenv
from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import (
    LoginManager,
    current_user,
    login_required,
    login_user,
    logout_user,
)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename
from PIL import Image, UnidentifiedImageError
from sqlalchemy import inspect

from models import (
    BulkRequirement,
    Enquiry,
    Order,
    ProcessorProfile,
    Product,
    RequirementProposal,
    TransporterProfile,
    DeliveryJob,
    User,
    WasteListing,
    WASTE_CATEGORIES,
    db,
)
from services.recommendations import (
    get_dashboard_recommendations,
    get_waste_insights,
    match_processors_for_waste,
    match_requirements_for_waste,
    match_waste_for_requirement,
)
from services.ai_advisor import analyze_waste_opportunity, generate_marketing_kit

load_dotenv()

login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.login_message_category = "info"

ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "gif"}


def _database_url_from_environment():
    database_url = os.environ.get("DATABASE_URL", "sqlite:///cwe.db")
    if database_url.startswith("postgres://"):
        return database_url.replace("postgres://", "postgresql://", 1)
    return database_url


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", "local-development-key-change-me"),
        SQLALCHEMY_DATABASE_URI=_database_url_from_environment(),
        GEMINI_API_KEY=os.environ.get("GEMINI_API_KEY", ""),
        GEMINI_MODEL=os.environ.get("GEMINI_MODEL", "gemini-3.8-flash"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        MAX_CONTENT_LENGTH=5 * 1024 * 1024,
        UPLOAD_FOLDER=str(Path(app.root_path) / "static" / "uploads"),
    )
    if test_config:
        app.config.update(test_config)

    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)
    db.init_app(app)
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    def migrate_existing_columns():
        existing_tables = set(inspect(db.engine).get_table_names())
        migrations = {
            "user": (
                "is_verified",
                'ALTER TABLE "user" ADD COLUMN is_verified BOOLEAN NOT NULL DEFAULT FALSE',
            ),
            "order": (
                "payment_status",
                'ALTER TABLE "order" ADD COLUMN payment_status VARCHAR(30) NOT NULL DEFAULT \'unpaid\'',
            ),
        }
        for table_name, (column_name, statement) in migrations.items():
            if table_name not in existing_tables:
                continue
            column_names = {column["name"] for column in inspect(db.engine).get_columns(table_name)}
            if column_name in column_names:
                continue
            try:
                with db.engine.begin() as connection:
                    connection.exec_driver_sql(statement)
            except Exception:
                refreshed_names = {
                    column["name"]
                    for column in inspect(db.engine).get_columns(table_name)
                }
                if column_name not in refreshed_names:
                    raise

    @app.context_processor
    def inject_template_values():
        return {"waste_categories": WASTE_CATEGORIES}

    def role_required(*roles):
        def decorator(view):
            @wraps(view)
            @login_required
            def wrapped(*args, **kwargs):
                if current_user.role not in roles:
                    abort(403)
                return view(*args, **kwargs)

            return wrapped

        return decorator

    def save_image(upload):
        if not upload or not upload.filename:
            return None
        filename = secure_filename(upload.filename)
        if "." not in filename:
            raise ValueError("Choose a JPG, PNG, WEBP, or GIF image.")
        extension = filename.rsplit(".", 1)[1].lower()
        if extension not in ALLOWED_IMAGE_EXTENSIONS:
            raise ValueError("Choose a JPG, PNG, WEBP, or GIF image.")
        stored_filename = f"{uuid.uuid4().hex}.{extension}"
        upload.save(Path(app.config["UPLOAD_FOLDER"]) / stored_filename)
        return stored_filename

    @app.errorhandler(413)
    def image_too_large(_error):
        flash("That image is too large. Please choose a file under 5 MB.", "error")
        return redirect(request.referrer or url_for("waste_market")), 413

    @app.route("/")
    def index():
        latest_listings = WasteListing.query.filter_by(status="available").order_by(
            WasteListing.created_at.desc()
        ).limit(3).all()
        products_count = Product.query.count()
        return render_template(
            "index.html", latest_listings=latest_listings, products_count=products_count
        )

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if current_user.is_authenticated:
            return redirect(url_for("dashboard"))
        roles = ["farmer", "buyer", "processor", "manufacturer", "consumer", "transporter", "admin"]
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            role = request.form.get("role", "")
            if not name or not email or len(password) < 8 or role not in roles:
                flash("Complete every field and use a password of at least 8 characters.", "error")
            elif role == "admin":
                flash("Admin accounts must be provisioned by an authorized administrator.", "error")
            elif User.query.filter_by(email=email).first():
                flash("An account already uses that email address.", "error")
            else:
                user = User(
                    name=name,
                    email=email,
                    password_hash=generate_password_hash(password),
                    role=role,
                    location=request.form.get("location", "").strip(),
                    phone=request.form.get("phone", "").strip(),
                )
                db.session.add(user)
                db.session.commit()
                login_user(user)
                flash("Welcome to Crop Waste Exchange!", "success")
                return redirect(url_for("dashboard"))
        return render_template("register.html", roles=roles)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if current_user.is_authenticated:
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            user = User.query.filter_by(email=email).first()
            if user and check_password_hash(user.password_hash, password):
                login_user(user, remember=bool(request.form.get("remember")))
                flash(f"Welcome back, {user.name.split()[0]}!", "success")
                return redirect(request.args.get("next") or url_for("dashboard"))
            flash("Email or password is incorrect.", "error")
        return render_template("login.html")

    @app.route("/logout", methods=["POST"])
    @login_required
    def logout():
        logout_user()
        flash("You have been signed out.", "info")
        return redirect(url_for("index"))

    @app.route("/dashboard")
    @login_required
    def dashboard():
        products = []
        enquiries = []
        listings = []
        incoming_enquiries = []
        transporter_jobs = []
        if current_user.role == "transporter":
            transporter_jobs = DeliveryJob.query.filter_by(
                transporter_id=current_user.id
            ).order_by(DeliveryJob.updated_at.desc()).all()
        if current_user.role == "manufacturer":
            products = Product.query.filter_by(manufacturer_id=current_user.id).order_by(
                Product.created_at.desc()
            ).all()
        elif current_user.role in {"buyer", "processor"}:
            enquiries = Enquiry.query.filter_by(buyer_id=current_user.id).order_by(
                Enquiry.created_at.desc()
            ).all()
        elif current_user.role == "farmer":
            listings = WasteListing.query.filter_by(seller_id=current_user.id).order_by(
                WasteListing.created_at.desc()
            ).all()
            listing_ids = [listing.id for listing in listings]
            incoming_enquiries = (
                Enquiry.query.filter(Enquiry.listing_id.in_(listing_ids))
                .order_by(Enquiry.created_at.desc())
                .all()
                if listing_ids
                else []
            )
        received_proposals = (
            RequirementProposal.query.join(BulkRequirement)
            .filter(BulkRequirement.buyer_id == current_user.id)
            .order_by(RequirementProposal.created_at.desc())
            .all()
        )
        sent_proposals = RequirementProposal.query.filter_by(
            supplier_id=current_user.id
        ).order_by(RequirementProposal.created_at.desc()).all()
        orders = Order.query.filter(
            db.or_(Order.buyer_id == current_user.id, Order.seller_id == current_user.id)
        ).order_by(Order.created_at.desc()).all()
        active_orders = sum(order.status in {"confirmed", "pickup_scheduled"} for order in orders)
        recommendations = get_dashboard_recommendations(current_user)
        return render_template(
            "dashboard.html",
            products=products,
            enquiries=enquiries,
            listings=listings,
            incoming_enquiries=incoming_enquiries,
            received_proposals=received_proposals,
            sent_proposals=sent_proposals,
            orders=orders,
            active_orders=active_orders,
            recommendations=recommendations,
            transporter_jobs=transporter_jobs,
        )

    @app.route("/discover", methods=["GET", "POST"])
    def discover():
        material = request.values.get("material", "").strip()
        quantity_raw = request.values.get("quantity_kg", "500").strip()
        try:
            quantity_kg = float(quantity_raw)
            if not math.isfinite(quantity_kg) or quantity_kg <= 0:
                raise ValueError
        except ValueError:
            quantity_kg = 500
            flash("Enter a quantity greater than zero. Showing matches for 500 kg.", "error")
        insights = None
        processors = []
        requirements = []
        products = []
        if material:
            insights = get_waste_insights(material, "")
            query_listing = SimpleNamespace(
                title=material,
                category=insights["category"],
                quantity_kg=quantity_kg,
                location=current_user.location if current_user.is_authenticated else "",
            )
            processors = match_processors_for_waste(query_listing, limit=5)
            requirements = match_requirements_for_waste(query_listing, limit=5)
            material_keywords = set(
                key
                for key in ("banana", "pseudostem", "coconut", "husk", "shell", "rice",
                            "straw", "paddy", "sugarcane", "bagasse", "manure", "dung",
                            "vegetable", "fruit", "plastic", "mulch")
                if key in material.casefold()
            )
            products = [
                product
                for product in Product.query.order_by(Product.created_at.desc()).all()
                if material_keywords
                & {
                    key
                    for key in ("banana", "pseudostem", "coconut", "husk", "shell", "rice",
                                "straw", "paddy", "sugarcane", "bagasse", "manure", "dung",
                                "vegetable", "fruit", "plastic", "mulch")
                    if key in f"{product.name} {product.source_waste}".casefold()
                }
            ]
        return render_template(
            "discover.html",
            material=material,
            quantity_kg=quantity_kg,
            insights=insights,
            processors=processors,
            requirements=requirements,
            products=products,
        )

    @app.route("/ai/waste-finder", methods=["GET", "POST"])
    def ai_waste_finder():
        result = None
        matching_processors = []
        matching_requirements = []
        material = ""
        quantity_kg = 500
        language = "English"
        image_mime_type = None
        if request.method == "POST":
            material = request.form.get("waste_text", "").strip()
            language = request.form.get("language", "English")
            if language not in {"English", "Tamil", "Hindi"}:
                language = "English"
            try:
                quantity_kg = float(request.form.get("quantity_kg", 500))
                if not math.isfinite(quantity_kg) or quantity_kg <= 0:
                    raise ValueError
            except ValueError:
                quantity_kg = 500
                flash("Enter a quantity greater than zero. Showing matches for 500 kg.", "error")

            image = request.files.get("image")
            image_bytes = None
            if image and image.filename:
                filename = secure_filename(image.filename)
                extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
                if extension not in {"jpg", "jpeg", "png", "webp"}:
                    flash("Upload a JPG, PNG, or WEBP photo.", "error")
                    return render_template(
                        "ai_waste_finder.html",
                        result=None,
                        material=material,
                        quantity_kg=quantity_kg,
                        language=language,
                    )
                image_bytes = image.read()
                try:
                    with Image.open(io.BytesIO(image_bytes)) as uploaded_image:
                        image_format = uploaded_image.format
                        uploaded_image.verify()
                    format_mimes = {
                        "JPEG": "image/jpeg",
                        "PNG": "image/png",
                        "WEBP": "image/webp",
                    }
                    image_mime_type = format_mimes.get(image_format)
                    if not image_mime_type:
                        raise ValueError("Unsupported image format.")
                except (
                    Image.DecompressionBombError,
                    UnidentifiedImageError,
                    OSError,
                    ValueError,
                ):
                    flash("The uploaded file is not a valid JPG, PNG, or WEBP image.", "error")
                    return render_template(
                        "ai_waste_finder.html",
                        result=None,
                        material=material,
                        quantity_kg=quantity_kg,
                        language=language,
                    )
            if not material and not image_bytes:
                flash("Enter a waste material or upload a photo to analyze.", "error")
            else:
                result = analyze_waste_opportunity(
                    waste_text=material,
                    image_bytes=image_bytes,
                    mime_type=image_mime_type,
                    language=language,
                )
                match_listing = SimpleNamespace(
                    title=result["identified_material"],
                    category=result["category"],
                    quantity_kg=quantity_kg,
                    location=current_user.location if current_user.is_authenticated else "",
                )
                matching_processors = match_processors_for_waste(match_listing, limit=5)
                matching_requirements = match_requirements_for_waste(match_listing, limit=5)
        return render_template(
            "ai_waste_finder.html",
            result=result,
            material=material,
            quantity_kg=quantity_kg,
            language=language,
            matching_processors=matching_processors,
            matching_requirements=matching_requirements,
        )

    @app.route("/ai/marketing-studio", methods=["GET", "POST"])
    def ai_marketing_studio():
        kit = None
        form_data = {
            "product_name": "",
            "source_waste": "",
            "target_audience": "",
            "key_features": "",
            "language": "English",
        }
        if request.method == "POST":
            form_data.update({
                key: request.form.get(key, "").strip()
                for key in ("product_name", "source_waste", "target_audience", "key_features")
            })
            language = request.form.get("language", "English")
            form_data["language"] = language if language in {"English", "Tamil", "Hindi"} else "English"
            if not form_data["product_name"] or not form_data["source_waste"]:
                flash("Product name and source agricultural waste are required.", "error")
            else:
                kit = generate_marketing_kit(
                    product_name=form_data["product_name"],
                    source_waste=form_data["source_waste"],
                    target_audience=form_data["target_audience"],
                    key_features=form_data["key_features"],
                    language=form_data["language"],
                )
        return render_template(
            "ai_marketing_studio.html", kit=kit, form_data=form_data
        )

    @app.route("/waste")
    def waste_market():
        query = WasteListing.query.filter_by(status="available")
        search = request.args.get("q", "").strip()
        category = request.args.get("category", "").strip()
        location = request.args.get("location", "").strip()
        if search:
            term = f"%{search}%"
            query = query.filter(
                db.or_(
                    WasteListing.title.ilike(term),
                    WasteListing.description.ilike(term),
                    WasteListing.location.ilike(term),
                )
            )
        if category in WASTE_CATEGORIES:
            query = query.filter_by(category=category)
        if location:
            query = query.filter(WasteListing.location.ilike(f"%{location}%"))
        listings = query.order_by(WasteListing.created_at.desc()).all()
        locations = [
            row[0]
            for row in db.session.query(WasteListing.location)
            .filter_by(status="available")
            .distinct()
            .order_by(WasteListing.location)
            .all()
        ]
        return render_template(
            "waste_market.html",
            listings=listings,
            search=search,
            selected_category=category,
            selected_location=location,
            locations=locations,
        )

    @app.route("/waste/add", methods=["GET", "POST"])
    @role_required("farmer")
    def add_waste():
        form_values = request.form if request.method == "POST" else request.args
        if request.method == "POST":
            try:
                title = request.form.get("title", "").strip()
                category = request.form.get("category", "")
                quantity = float(request.form.get("quantity_kg", 0))
                price = float(request.form.get("price_per_kg", 0))
                if not title or category not in WASTE_CATEGORIES or quantity <= 0 or price < 0:
                    raise ValueError("Enter a title, valid category, positive quantity, and valid price.")
                image_filename = save_image(request.files.get("image"))
                listing = WasteListing(
                    seller_id=current_user.id,
                    title=title,
                    category=category,
                    quantity_kg=quantity,
                    price_per_kg=price,
                    condition=request.form.get("condition", "Dry").strip(),
                    location=request.form.get("location", "").strip() or current_user.location,
                    description=request.form.get("description", "").strip(),
                    image_filename=image_filename,
                )
                db.session.add(listing)
                db.session.commit()
                flash("Your waste listing is now live.", "success")
                return redirect(url_for("waste_detail", listing_id=listing.id))
            except ValueError as error:
                flash(str(error), "error")
        requested_category = form_values.get("category", "")
        return render_template(
            "add_waste.html",
            prefill={
                "title": form_values.get("title", ""),
                "category": requested_category if requested_category in WASTE_CATEGORIES else "",
                "description": form_values.get("description", ""),
            },
        )

    @app.route("/waste/<int:listing_id>", methods=["GET", "POST"])
    def waste_detail(listing_id):
        listing = db.get_or_404(WasteListing, listing_id)
        if request.method == "POST":
            if not current_user.is_authenticated:
                return redirect(url_for("login", next=request.path))
            if current_user.role not in {"buyer", "processor"}:
                abort(403)
            if listing.seller_id == current_user.id:
                flash("You cannot enquire about your own listing.", "error")
                return redirect(url_for("waste_detail", listing_id=listing.id))
            if listing.status != "available":
                flash("This listing is no longer available.", "error")
                return redirect(url_for("waste_detail", listing_id=listing.id))
            try:
                quantity = float(request.form.get("requested_qty_kg", 0))
                if quantity <= 0 or quantity > listing.quantity_kg:
                    raise ValueError("Requested quantity must be greater than zero and no more than the available amount.")
                enquiry = Enquiry(
                    listing_id=listing.id,
                    buyer_id=current_user.id,
                    requested_qty_kg=quantity,
                    message=request.form.get("message", "").strip(),
                )
                db.session.add(enquiry)
                db.session.commit()
                flash("Enquiry sent. The seller will be in touch.", "success")
                return redirect(url_for("dashboard"))
            except ValueError as error:
                flash(str(error), "error")
        return render_template(
            "waste_detail.html",
            listing=listing,
            waste_insights=get_waste_insights(listing.title, listing.category),
            matching_processors=match_processors_for_waste(listing),
            matching_requirements=match_requirements_for_waste(listing),
        )

    @app.route("/products")
    def product_market():
        search = request.args.get("q", "").strip()
        query = Product.query
        if search:
            term = f"%{search}%"
            query = query.filter(
                db.or_(Product.name.ilike(term), Product.source_waste.ilike(term))
            )
        products = query.order_by(Product.created_at.desc()).all()
        return render_template("product_market.html", products=products, search=search)

    @app.route("/products/add", methods=["GET", "POST"])
    @role_required("manufacturer")
    def add_product():
        form_values = request.form if request.method == "POST" else request.args
        if request.method == "POST":
            try:
                name = request.form.get("name", "").strip()
                source_waste = request.form.get("source_waste", "").strip()
                price = float(request.form.get("price", 0))
                stock_qty = float(request.form.get("stock_qty", 0))
                unit = request.form.get("unit", "").strip()
                if not name or not source_waste or not unit or price < 0 or stock_qty < 0:
                    raise ValueError("Enter a product, source material, unit, and valid price and stock.")
                image_filename = save_image(request.files.get("image"))
                product = Product(
                    manufacturer_id=current_user.id,
                    name=name,
                    source_waste=source_waste,
                    price=price,
                    unit=unit,
                    stock_qty=stock_qty,
                    description=request.form.get("description", "").strip(),
                    image_filename=image_filename,
                )
                db.session.add(product)
                db.session.commit()
                flash("Your sustainable product has been published.", "success")
                return redirect(url_for("product_market"))
            except ValueError as error:
                flash(str(error), "error")
        return render_template(
            "add_product.html",
            prefill={
                "name": form_values.get("name", ""),
                "source_waste": form_values.get("source_waste", ""),
                "description": form_values.get("description", ""),
            },
        )

    @app.route("/dashboard/listings/<int:listing_id>/sold", methods=["POST"])
    @role_required("farmer")
    def mark_sold(listing_id):
        listing = db.get_or_404(WasteListing, listing_id)
        if listing.seller_id != current_user.id:
            abort(403)
        listing.status = "sold"
        db.session.commit()
        flash("Listing marked as sold.", "success")
        return redirect(url_for("dashboard"))

    @app.route("/dashboard/enquiries/<int:enquiry_id>/<action>", methods=["POST"])
    @role_required("farmer")
    def update_enquiry(enquiry_id, action):
        if action not in {"accept", "reject"}:
            abort(404)
        enquiry = db.get_or_404(Enquiry, enquiry_id)
        if enquiry.listing.seller_id != current_user.id:
            abort(403)
        if enquiry.status != "pending":
            flash("This enquiry has already been resolved.", "error")
        else:
            enquiry.status = "accepted" if action == "accept" else "rejected"
            if action == "accept":
                db.session.add(
                    Order(
                        buyer_id=enquiry.buyer_id,
                        seller_id=enquiry.listing.seller_id,
                        item_title=enquiry.listing.title,
                        order_type="raw_waste",
                        quantity_display=f"{enquiry.requested_qty_kg:g} kg",
                        total_amount=enquiry.requested_qty_kg * enquiry.listing.price_per_kg,
                        status="confirmed",
                    )
                )
            db.session.commit()
            flash(f"Enquiry {enquiry.status}.", "success")
        return redirect(url_for("dashboard"))

    @app.route("/processors")
    def processors():
        material = request.args.get("material", "").strip()
        location = request.args.get("location", "").strip()
        services_only = request.args.get("services") in {"1", "true", "on"}
        query = ProcessorProfile.query
        if material:
            query = query.filter(ProcessorProfile.materials_required.ilike(f"%{material}%"))
        if location:
            query = query.filter(ProcessorProfile.location.ilike(f"%{location}%"))
        if services_only:
            query = query.filter_by(offers_processing_service=True)
        profiles = query.order_by(ProcessorProfile.company_name).all()
        return render_template(
            "processors.html",
            profiles=profiles,
            material=material,
            location=location,
            services_only=services_only,
        )

    @app.route("/processors/profile", methods=["GET", "POST"])
    @role_required("processor", "manufacturer")
    def processor_profile():
        profile = ProcessorProfile.query.filter_by(user_id=current_user.id).first()
        if request.method == "POST":
            try:
                company_name = request.form.get("company_name", "").strip()
                materials_required = request.form.get("materials_required", "").strip()
                capacity = float(request.form.get("monthly_capacity_tonnes", 0))
                min_purchase = float(request.form.get("min_purchase_kg", 0))
                technology = request.form.get("processing_technology", "").strip()
                products = request.form.get("products_manufactured", "").strip()
                location = request.form.get("location", "").strip()
                if (
                    not company_name
                    or not materials_required
                    or not technology
                    or not products
                    or not location
                    or not math.isfinite(capacity)
                    or capacity <= 0
                    or not math.isfinite(min_purchase)
                    or min_purchase <= 0
                ):
                    raise ValueError("Complete all fields and enter positive capacity and minimum purchase values.")
                if profile is None:
                    profile = ProcessorProfile(user_id=current_user.id)
                    db.session.add(profile)
                profile.company_name = company_name
                profile.materials_required = materials_required
                profile.monthly_capacity_tonnes = capacity
                profile.min_purchase_kg = min_purchase
                profile.processing_technology = technology
                profile.products_manufactured = products
                profile.offers_processing_service = bool(request.form.get("offers_processing_service"))
                profile.location = location
                db.session.commit()
                flash("Your processor profile has been saved.", "success")
                return redirect(url_for("processors"))
            except ValueError as error:
                flash(str(error), "error")
        return render_template("processor_profile.html", profile=profile)

    @app.route("/business-connect")
    def business_connect():
        category = request.args.get("category", "").strip()
        location = request.args.get("location", "").strip()
        query = BulkRequirement.query.filter_by(status="open")
        if category in WASTE_CATEGORIES:
            query = query.filter_by(waste_category=category)
        if location:
            query = query.filter(BulkRequirement.location.ilike(f"%{location}%"))
        requirements = query.order_by(BulkRequirement.created_at.desc()).all()
        return render_template(
            "business_connect.html",
            requirements=requirements,
            selected_category=category,
            location=location,
        )

    @app.route("/business-connect/add", methods=["GET", "POST"])
    @role_required("buyer", "processor", "manufacturer")
    def add_requirement():
        frequencies = ["One-time", "Monthly", "Weekly"]
        if request.method == "POST":
            try:
                title = request.form.get("title", "").strip()
                category = request.form.get("waste_category", "").strip()
                quantity = float(request.form.get("quantity_tonnes", 0))
                frequency = request.form.get("frequency", "")
                max_price = float(request.form.get("max_price_per_kg", -1))
                radius = float(request.form.get("preferred_radius_km", 0))
                location = request.form.get("location", "").strip()
                if (
                    not title
                    or category not in WASTE_CATEGORIES
                    or frequency not in frequencies
                    or not location
                    or not math.isfinite(quantity)
                    or quantity <= 0
                    or not math.isfinite(max_price)
                    or max_price < 0
                    or not math.isfinite(radius)
                    or radius <= 0
                ):
                    raise ValueError("Enter a title, valid category, quantity, frequency, price, radius, and location.")
                requirement = BulkRequirement(
                    buyer_id=current_user.id,
                    title=title,
                    waste_category=category,
                    quantity_tonnes=quantity,
                    frequency=frequency,
                    max_price_per_kg=max_price,
                    preferred_radius_km=radius,
                    location=location,
                    details=request.form.get("details", "").strip(),
                )
                db.session.add(requirement)
                db.session.commit()
                flash("Your bulk requirement is now open to suppliers.", "success")
                return redirect(url_for("requirement_detail", requirement_id=requirement.id))
            except ValueError as error:
                flash(str(error), "error")
        return render_template("add_requirement.html", frequencies=frequencies)

    @app.route("/business-connect/<int:requirement_id>", methods=["GET", "POST"])
    def requirement_detail(requirement_id):
        requirement = db.get_or_404(BulkRequirement, requirement_id)
        if request.method == "POST":
            if not current_user.is_authenticated:
                return redirect(url_for("login", next=request.path))
            if current_user.role not in {"farmer", "processor", "manufacturer"}:
                abort(403)
            if current_user.id == requirement.buyer_id:
                flash("You cannot submit a proposal to your own requirement.", "error")
                return redirect(url_for("requirement_detail", requirement_id=requirement.id))
            if requirement.status != "open":
                flash("This requirement is no longer open to proposals.", "error")
                return redirect(url_for("requirement_detail", requirement_id=requirement.id))
            try:
                quantity = float(request.form.get("offered_qty_tonnes", 0))
                price = float(request.form.get("price_per_kg", -1))
                if (
                    not math.isfinite(quantity)
                    or quantity <= 0
                    or quantity > requirement.quantity_tonnes
                    or not math.isfinite(price)
                    or price < 0
                    or price > requirement.max_price_per_kg
                ):
                    raise ValueError("Enter a valid offered quantity and a price within the buyer's maximum.")
                proposal = RequirementProposal(
                    requirement_id=requirement.id,
                    supplier_id=current_user.id,
                    offered_qty_tonnes=quantity,
                    price_per_kg=price,
                    message=request.form.get("message", "").strip(),
                )
                db.session.add(proposal)
                db.session.commit()
                flash("Your proposal has been sent to the buyer.", "success")
                return redirect(url_for("dashboard"))
            except ValueError as error:
                flash(str(error), "error")
        return render_template(
            "business_connect_detail.html",
            requirement=requirement,
            matching_supplies=match_waste_for_requirement(requirement),
        )

    @app.route("/business-connect/proposals/<int:proposal_id>/<action>", methods=["POST"])
    @login_required
    def update_proposal(proposal_id, action):
        if action not in {"accept", "reject"}:
            abort(404)
        proposal = db.get_or_404(RequirementProposal, proposal_id)
        if proposal.requirement.buyer_id != current_user.id:
            abort(403)
        if proposal.status != "pending" or proposal.requirement.status != "open":
            flash("This proposal has already been resolved.", "error")
        else:
            proposal.status = "accepted" if action == "accept" else "rejected"
            if action == "accept":
                requirement = proposal.requirement
                requirement.status = "fulfilled"
                db.session.add(
                    Order(
                        buyer_id=requirement.buyer_id,
                        seller_id=proposal.supplier_id,
                        item_title=requirement.title,
                        order_type="bulk_contract",
                        quantity_display=f"{proposal.offered_qty_tonnes:g} tonnes",
                        total_amount=proposal.offered_qty_tonnes
                        * 1000
                        * proposal.price_per_kg,
                        status="confirmed",
                    )
                )
            db.session.commit()
            flash(f"Proposal {proposal.status}.", "success")
        return redirect(url_for("dashboard"))

    @app.route("/orders")
    @login_required
    def orders():
        user_orders = Order.query.filter(
            db.or_(Order.buyer_id == current_user.id, Order.seller_id == current_user.id)
        ).order_by(Order.created_at.desc()).all()
        return render_template("orders.html", orders=user_orders)

    @app.route("/orders/<int:order_id>/advance", methods=["POST"])
    @login_required
    def advance_order(order_id):
        order = db.get_or_404(Order, order_id)
        if current_user.id not in {order.buyer_id, order.seller_id}:
            abort(403)
        next_status = {"confirmed": "pickup_scheduled", "pickup_scheduled": "completed"}
        if order.status not in next_status:
            flash("This order cannot be advanced further.", "error")
        else:
            order.status = next_status[order.status]
            db.session.commit()
            flash(f"Order updated to {order.status.replace('_', ' ')}.", "success")
        return redirect(url_for("orders"))

    @app.route("/orders/<int:order_id>/escrow", methods=["POST"])
    @login_required
    def confirm_escrow(order_id):
        order = db.get_or_404(Order, order_id)
        if order.buyer_id != current_user.id:
            abort(403)
        if order.status != "confirmed" or order.payment_status != "unpaid":
            flash("Only confirmed unpaid orders can be placed in escrow.", "error")
            return redirect(url_for("orders"))
        if order.delivery_job is not None:
            flash("A pickup job already exists for this order.", "error")
            return redirect(url_for("orders"))
        order.payment_status = "escrow_held"
        order.status = "pickup_scheduled"
        db.session.add(
            DeliveryJob(
                order=order,
                pickup_location=order.seller.location or "Location to be confirmed",
                drop_location=order.buyer.location or "Location to be confirmed",
                estimated_fee=None,
                status="open_for_pickup",
            )
        )
        db.session.commit()
        flash("Escrow held. Your pickup request is now visible to transporters.", "success")
        return redirect(url_for("orders"))

    @app.route("/logistics")
    def logistics():
        transporters = (
            TransporterProfile.query.join(User)
            .filter(User.role == "transporter")
            .order_by(TransporterProfile.created_at.desc())
            .all()
        )
        open_jobs = DeliveryJob.query.filter_by(status="open_for_pickup").order_by(
            DeliveryJob.updated_at.desc()
        ).all()
        if current_user.is_authenticated and current_user.role == "transporter":
            my_jobs = DeliveryJob.query.filter_by(
                transporter_id=current_user.id
            ).order_by(DeliveryJob.updated_at.desc()).all()
        else:
            my_jobs = []
        return render_template(
            "logistics.html",
            transporters=transporters,
            open_jobs=open_jobs,
            my_jobs=my_jobs,
        )

    @app.route("/logistics/profile", methods=["GET", "POST"])
    @role_required("transporter")
    def transporter_profile():
        profile = TransporterProfile.query.filter_by(user_id=current_user.id).first()
        if request.method == "POST":
            try:
                vehicle_type = request.form.get("vehicle_type", "").strip()
                max_load = float(request.form.get("max_load_tonnes", 0))
                service_area = request.form.get("service_area", "").strip()
                rate = float(request.form.get("rate_per_km", -1))
                if (
                    not vehicle_type
                    or not service_area
                    or not math.isfinite(max_load)
                    or max_load <= 0
                    or not math.isfinite(rate)
                    or rate < 0
                ):
                    raise ValueError("Enter a vehicle, service area, positive load capacity, and valid rate.")
                if profile is None:
                    profile = TransporterProfile(user_id=current_user.id)
                    db.session.add(profile)
                profile.vehicle_type = vehicle_type
                profile.max_load_tonnes = max_load
                profile.service_area = service_area
                profile.rate_per_km = rate
                profile.is_available = bool(request.form.get("is_available"))
                db.session.commit()
                flash("Your transporter profile has been saved.", "success")
                return redirect(url_for("logistics"))
            except ValueError as error:
                flash(str(error), "error")
        return render_template("transporter_profile.html", profile=profile)

    @app.route("/logistics/jobs/<int:job_id>/claim", methods=["POST"])
    @role_required("transporter")
    def claim_delivery_job(job_id):
        job = db.get_or_404(DeliveryJob, job_id)
        profile = TransporterProfile.query.filter_by(user_id=current_user.id).first()
        if profile is None or not profile.is_available:
            flash("Create an available transporter profile before claiming a pickup.", "error")
        elif job.status != "open_for_pickup" or job.transporter_id is not None:
            flash("This pickup has already been claimed.", "error")
        else:
            job.transporter = current_user
            job.status = "assigned"
            job.updated_at = db.func.now()
            db.session.commit()
            flash("Pickup claimed. Update the job when it is in transit.", "success")
        return redirect(url_for("logistics"))

    @app.route("/logistics/jobs/<int:job_id>/advance", methods=["POST"])
    @role_required("transporter")
    def advance_delivery_job(job_id):
        job = db.get_or_404(DeliveryJob, job_id)
        if job.transporter_id != current_user.id:
            abort(403)
        next_status = {"assigned": "in_transit", "in_transit": "delivered"}
        if job.status not in next_status:
            flash("This delivery job cannot be advanced further.", "error")
        else:
            job.status = next_status[job.status]
            job.updated_at = db.func.now()
            if job.status == "delivered":
                job.order.status = "completed"
                job.order.payment_status = "paid_released"
            db.session.commit()
            flash(f"Delivery status updated to {job.status.replace('_', ' ')}.", "success")
        return redirect(url_for("logistics"))

    @app.route("/market-intelligence")
    def market_intelligence():
        all_listings = WasteListing.query.filter(
            WasteListing.status.in_(["available", "sold"])
        ).all()
        total_listed_kg = sum(listing.quantity_kg for listing in all_listings)
        completed_orders = Order.query.filter_by(status="completed").all()

        def order_quantity_kg(order):
            try:
                quantity = float(order.quantity_display.split()[0])
            except (TypeError, ValueError, IndexError):
                return 0
            return quantity * 1000 if "tonne" in order.quantity_display.casefold() else quantity

        diverted_kg = sum(
            order_quantity_kg(order)
            for order in completed_orders
            if order.order_type in {"raw_waste", "bulk_contract"}
        )
        total_gmv = sum(
            order.total_amount
            for order in Order.query.filter(Order.status != "cancelled").all()
        )
        active_verified_processors = (
            ProcessorProfile.query.join(User)
            .filter(User.is_verified.is_(True), User.role == "processor")
            .count()
        )
        active_verified_transporters = (
            TransporterProfile.query.join(User)
            .filter(
                User.is_verified.is_(True),
                User.role == "transporter",
                TransporterProfile.is_available.is_(True),
            )
            .count()
        )
        rows = []
        for category in WASTE_CATEGORIES:
            category_listings = [
                listing
                for listing in all_listings
                if listing.category == category and listing.status == "available"
            ]
            supply_kg = sum(listing.quantity_kg for listing in category_listings)
            asking_price = (
                sum(listing.price_per_kg for listing in category_listings)
                / len(category_listings)
                if category_listings
                else 0
            )
            demand_tonnes = sum(
                requirement.quantity_tonnes
                for requirement in BulkRequirement.query.filter_by(
                    waste_category=category, status="open"
                ).all()
            )
            demand_kg = demand_tonnes * 1000
            if demand_kg > supply_kg:
                signal = "High Demand"
            elif supply_kg and demand_kg and supply_kg <= demand_kg * 1.5:
                signal = "Balanced"
            elif not supply_kg and not demand_kg:
                signal = "Balanced"
            else:
                signal = "Surplus"
            rows.append({
                "category": category,
                "average_price": asking_price,
                "supply_kg": supply_kg,
                "demand_tonnes": demand_tonnes,
                "signal": signal,
            })
        max_supply = max((row["supply_kg"] for row in rows), default=0)
        return render_template(
            "market_intelligence.html",
            total_listed_kg=total_listed_kg,
            total_diverted_kg=diverted_kg,
            co2_prevented_kg=diverted_kg * 1.2,
            total_gmv=total_gmv,
            active_verified_processors=active_verified_processors,
            active_verified_transporters=active_verified_transporters,
            rows=rows,
            max_supply=max_supply,
        )

    @app.route("/admin")
    @role_required("admin")
    def admin_dashboard():
        users = User.query.filter(
            User.role.in_(["farmer", "processor", "manufacturer", "transporter"])
        ).order_by(User.role, User.name).all()
        listings = WasteListing.query.order_by(WasteListing.created_at.desc()).all()
        return render_template(
            "admin_dashboard.html",
            users=users,
            listings=listings,
            total_users=User.query.count(),
            total_listings=WasteListing.query.count(),
            total_products=Product.query.count(),
            total_requirements=BulkRequirement.query.count(),
            completed_orders=Order.query.filter_by(status="completed").count(),
        )

    @app.route("/admin/users/<int:user_id>/toggle-verify", methods=["POST"])
    @role_required("admin")
    def toggle_user_verification(user_id):
        user = db.get_or_404(User, user_id)
        if user.role not in {"farmer", "processor", "manufacturer", "transporter"}:
            abort(400)
        user.is_verified = not user.is_verified
        db.session.commit()
        flash(f"{user.name} {'verified' if user.is_verified else 'verification revoked'}.", "success")
        return redirect(url_for("admin_dashboard"))

    @app.route("/admin/listings/<int:listing_id>/toggle-status", methods=["POST"])
    @role_required("admin")
    def toggle_listing_status(listing_id):
        listing = db.get_or_404(WasteListing, listing_id)
        listing.status = "suspended" if listing.status == "available" else "available"
        db.session.commit()
        flash(
            f"Listing {listing.status}.",
            "success",
        )
        return redirect(url_for("admin_dashboard"))

    with app.app_context():
        db.create_all()
        migrate_existing_columns()
        if User.query.count() == 0:
            from seed import seed_all

            seed_all()

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=True)
