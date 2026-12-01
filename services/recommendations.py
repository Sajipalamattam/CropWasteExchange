import re

from models import (
    BulkRequirement,
    ProcessorProfile,
    Product,
    User,
    WasteListing,
    db,
)


def _pathway(category, products, methods, industries, tips):
    return {
        "category": category,
        "potential_products": products,
        "processing_methods": methods,
        "target_industries": industries,
        "quality_tips": tips,
    }


WASTE_PATHWAYS = {
    "banana": _pathway(
        "Crop Residues",
        ["Banana Fibre Yarn", "Biodegradable Plates", "Organic Compost"],
        ["Mechanical Decortication", "Pulping", "Composting"],
        ["Textile & Handicrafts", "Packaging", "Horticulture Nurseries"],
        "Process pseudostems soon after harvest; keep material shaded and avoid waterlogging.",
    ),
    "pseudostem": _pathway(
        "Crop Residues",
        ["Banana Fibre Yarn", "Biodegradable Plates", "Organic Compost"],
        ["Mechanical Decortication", "Pulping", "Composting"],
        ["Textile & Handicrafts", "Packaging", "Horticulture Nurseries"],
        "Process pseudostems soon after harvest; keep material shaded and avoid waterlogging.",
    ),
    "coconut": _pathway(
        "Plantation Waste",
        ["Coir Peat", "Coir Fibre", "Biodegradable Pots"],
        ["Mechanical Defibering", "Washing and Buffering", "Composting"],
        ["Horticulture Nurseries", "Mattress & Homeware", "Growing Media"],
        "Dry husks off the ground with good airflow; keep coir peat dry and protected from rain.",
    ),
    "husk": _pathway(
        "Plantation Waste",
        ["Coir Peat", "Rice Husk Biochar", "Growing Media"],
        ["Defibering", "Pyrolysis", "Composting"],
        ["Horticulture Nurseries", "Bio-energy Plants", "Soil Improvement"],
        "Keep husks dry, ventilated and covered. Separate soil and plastic contamination before storage.",
    ),
    "shell": _pathway(
        "Plantation Waste",
        ["Coconut Shell Charcoal", "Activated Carbon", "Handicrafts"],
        ["Carbonization", "Pyrolysis", "Shell Cutting and Polishing"],
        ["Water Filtration", "Bio-energy Plants", "Homeware"],
        "Store shells under cover and keep them dry to prevent mould and inconsistent carbonization.",
    ),
    "rice": _pathway(
        "Crop Residues",
        ["Rice Husk Biochar", "Animal Feed", "Mushroom Substrate"],
        ["Pyrolysis", "Briquetting", "Composting"],
        ["Bio-energy Plants", "Horticulture Nurseries", "Livestock"],
        "Dry straw and husk promptly; stack off the soil under a ventilated, rain-protected cover.",
    ),
    "straw": _pathway(
        "Crop Residues",
        ["Animal Feed", "Mushroom Substrate", "Organic Compost"],
        ["Baling", "Chopping", "Anaerobic Digestion"],
        ["Livestock", "Mushroom Cultivation", "Bio-energy Plants"],
        "Bale only dry straw and store it off the ground with airflow to reduce mould and fire risk.",
    ),
    "paddy": _pathway(
        "Crop Residues",
        ["Rice Husk Biochar", "Animal Feed", "Mushroom Substrate"],
        ["Baling", "Pyrolysis", "Composting"],
        ["Bio-energy Plants", "Livestock", "Horticulture Nurseries"],
        "Keep paddy residues dry after harvest; cover stacks while allowing ventilation.",
    ),
    "sugarcane": _pathway(
        "Agro-Processing Waste",
        ["Bagasse Briquettes", "Paper Pulp", "Organic Compost"],
        ["Briquetting", "Pulping", "Anaerobic Digestion"],
        ["Paper & Packaging", "Bio-energy Plants", "Horticulture Nurseries"],
        "Use bagasse promptly or dry it evenly; store under cover with airflow to prevent fermentation.",
    ),
    "bagasse": _pathway(
        "Agro-Processing Waste",
        ["Bagasse Briquettes", "Paper Pulp", "Organic Compost"],
        ["Briquetting", "Pulping", "Anaerobic Digestion"],
        ["Paper & Packaging", "Bio-energy Plants", "Horticulture Nurseries"],
        "Use bagasse promptly or dry it evenly; store under cover with airflow to prevent fermentation.",
    ),
    "manure": _pathway(
        "Animal Waste",
        ["Organic Vermicompost", "Biogas", "Soil Conditioner"],
        ["Vermicomposting", "Anaerobic Digestion", "Aerobic Composting"],
        ["Organic Farming", "Bio-energy Plants", "Horticulture Nurseries"],
        "Compost or digest fresh manure promptly. Keep it contained to limit runoff and retain nutrients.",
    ),
    "dung": _pathway(
        "Animal Waste",
        ["Organic Vermicompost", "Biogas", "Soil Conditioner"],
        ["Vermicomposting", "Anaerobic Digestion", "Aerobic Composting"],
        ["Organic Farming", "Bio-energy Plants", "Horticulture Nurseries"],
        "Compost or digest fresh dung promptly. Keep it contained to limit runoff and retain nutrients.",
    ),
    "vegetable": _pathway(
        "Fruit & Vegetable Waste",
        ["Organic Compost", "Biogas", "Animal Feed"],
        ["Anaerobic Digestion", "Composting", "Feed Preparation"],
        ["Bio-energy Plants", "Livestock", "Organic Farming"],
        "Separate spoiled and non-organic material; process wet market residues quickly in covered bins.",
    ),
    "fruit": _pathway(
        "Fruit & Vegetable Waste",
        ["Fruit Pulp", "Organic Compost", "Biogas"],
        ["Pulping", "Anaerobic Digestion", "Composting"],
        ["Food Processing", "Bio-energy Plants", "Organic Farming"],
        "Sort and process fruit residues quickly; keep them shaded in clean, covered containers.",
    ),
    "plastic": _pathway(
        "Agricultural Plastics",
        ["Recycled Plastic Lumber", "Irrigation Components", "Recycled Pellets"],
        ["Sorting and Washing", "Mechanical Recycling", "Pelletizing"],
        ["Recycling", "Agricultural Supplies", "Construction"],
        "Keep plastics dry and segregated by type; remove soil and never burn agricultural film.",
    ),
    "mulch": _pathway(
        "Agricultural Plastics",
        ["Recycled Mulch Film", "Recycled Plastic Pellets"],
        ["Sorting and Washing", "Mechanical Recycling", "Pelletizing"],
        ["Recycling", "Agricultural Supplies", "Construction"],
        "Shake off soil, keep film separate from organic residues, and store dry before collection.",
    ),
}

FALLBACK_PATHWAY = _pathway(
    "Agricultural Residues",
    ["Organic Compost", "Biogas", "Soil Conditioner"],
    ["Composting", "Anaerobic Digestion", "Material Sorting"],
    ["Organic Farming", "Bio-energy Plants", "Horticulture Nurseries"],
    "Keep residues clean, dry where appropriate, and protected from rain and soil contamination.",
)

_REGIONS = (
    "vellore",
    "katpadi",
    "ranipet",
    "arcot",
    "gudiyatham",
    "vaniyambadi",
    "ambur",
    "tirupattur",
)


def _text(value):
    return str(value or "").lower()


def _matching_pathway_keys(value):
    text = _text(value)
    return [keyword for keyword in WASTE_PATHWAYS if keyword in text]


def _keywords(value):
    return set(_matching_pathway_keys(value))


def _location_region(location):
    text = _text(location)
    for region in _REGIONS:
        if region in text:
            return region.title()
    parts = [part.strip() for part in re.split(r"[,/|-]", str(location or "")) if part.strip()]
    return parts[0].title() if parts else ""


def _same_region(first, second):
    first_region = _location_region(first)
    second_region = _location_region(second)
    return bool(first_region and second_region and first_region.casefold() == second_region.casefold())


def get_waste_insights(title, category):
    keys = list(dict.fromkeys(_matching_pathway_keys(f"{title} {category}")))
    pathways = [WASTE_PATHWAYS[key] for key in keys] or [FALLBACK_PATHWAY]
    normalized_category = _text(category).strip()
    if normalized_category in {
        "crop residues",
        "plantation waste",
        "fruit & vegetable waste",
        "animal waste",
        "agro-processing waste",
        "horticultural residues",
        "agricultural plastics",
    }:
        inferred_category = category
    else:
        title_keywords = _matching_pathway_keys(title)
        priority = (
            "banana", "pseudostem", "coconut", "rice", "paddy", "straw",
            "sugarcane", "bagasse", "manure", "dung", "vegetable", "fruit",
            "plastic", "mulch", "shell", "husk",
        )
        primary_key = next((key for key in priority if key in title_keywords), None)
        inferred_category = WASTE_PATHWAYS[primary_key]["category"] if primary_key else pathways[0]["category"]
    return {
        "category": inferred_category,
        "potential_products": list(dict.fromkeys(
            item for pathway in pathways for item in pathway["potential_products"]
        )),
        "processing_methods": list(dict.fromkeys(
            item for pathway in pathways for item in pathway["processing_methods"]
        )),
        "target_industries": list(dict.fromkeys(
            item for pathway in pathways for item in pathway["target_industries"]
        )),
        "quality_tips": list(dict.fromkeys(pathway["quality_tips"] for pathway in pathways)),
        "pathways": pathways,
    }


def match_processors_for_waste(waste_listing, limit=4):
    waste_text = f"{waste_listing.title} {waste_listing.category}"
    waste_keywords = _keywords(waste_text)
    matches = []
    for processor in ProcessorProfile.query.all():
        overlap = waste_keywords & _keywords(processor.materials_required)
        score = 0
        reasons = []
        if overlap:
            score += 50
            material = next(iter(overlap))
            reasons.append(f"Matches {material.title()}")
        if _same_region(waste_listing.location, processor.location):
            score += 25
            reasons.append(f"Same region: {_location_region(waste_listing.location)}")
        if waste_listing.quantity_kg >= processor.min_purchase_kg:
            score += 15
            reasons.append(f"Meets {processor.min_purchase_kg:g} kg minimum")
        if score:
            matches.append({
                "processor": processor,
                "match_reasons": reasons,
                "match_score": round(score / 90 * 100),
            })
    matches.sort(key=lambda match: (match["match_score"], match["processor"].company_name), reverse=True)
    return matches[:max(0, limit)]


def match_requirements_for_waste(waste_listing, limit=4):
    listing_keywords = _keywords(f"{waste_listing.title} {waste_listing.category}")
    query = BulkRequirement.query.filter_by(status="open")
    matches = []
    for requirement in query.all():
        requirement_keywords = _keywords(
            f"{requirement.title} {requirement.waste_category} {requirement.details}"
        )
        category_match = requirement.waste_category.casefold() == waste_listing.category.casefold()
        overlap = listing_keywords & requirement_keywords
        if not category_match and not overlap:
            continue
        score = 50 if overlap else 25
        reasons = ["Matches material keywords"] if overlap else ["Matches waste category"]
        if _same_region(waste_listing.location, requirement.location):
            score += 25
            reasons.append(f"Same region: {_location_region(waste_listing.location)}")
        matches.append({
            "requirement": requirement,
            "match_reasons": reasons,
            "match_score": round(score / 75 * 100),
        })
    matches.sort(key=lambda match: (match["match_score"], match["requirement"].created_at), reverse=True)
    return matches[:max(0, limit)]


def match_waste_for_requirement(bulk_requirement, limit=5):
    requirement_keywords = _keywords(
        f"{bulk_requirement.title} {bulk_requirement.waste_category} {bulk_requirement.details}"
    )
    requirements_category = bulk_requirement.waste_category.casefold()
    matches = []
    for listing in WasteListing.query.filter_by(status="available").all():
        overlap = requirement_keywords & _keywords(f"{listing.title} {listing.category}")
        category_match = listing.category.casefold() == requirements_category
        if not overlap and not category_match:
            continue
        reasons = ["Matches material keywords"] if overlap else ["Matches waste category"]
        location_match = _same_region(listing.location, bulk_requirement.location)
        if location_match:
            reasons.append(f"Same region: {_location_region(listing.location)}")
        required_kg = bulk_requirement.quantity_tonnes * 1000
        quantity_fit = min(listing.quantity_kg / required_kg, 1) if required_kg > 0 else 0
        if quantity_fit >= 1:
            reasons.append("Meets requested quantity")
        score = (50 if overlap else 25) + (25 if location_match else 0) + round(quantity_fit * 25)
        matches.append({
            "listing": listing,
            "match_reasons": reasons,
            "match_score": min(100, score),
            "quantity_fit": quantity_fit,
            "location_match": location_match,
        })
    matches.sort(
        key=lambda match: (
            match["quantity_fit"],
            match["location_match"],
            match["match_score"],
        ),
        reverse=True,
    )
    return matches[:max(0, limit)]


def _matches_for_material(material, location="", quantity_kg=0):
    listing = type(
        "WasteQuery",
        (),
        {
            "title": material,
            "category": get_waste_insights(material, "").get("category", ""),
            "location": location,
            "quantity_kg": quantity_kg,
        },
    )()
    processors = match_processors_for_waste(listing, limit=5)
    supplies = []
    for item in WasteListing.query.filter_by(status="available").all():
        overlap = _keywords(material) & _keywords(f"{item.title} {item.category}")
        if overlap or item.category.casefold() == listing.category.casefold():
            supplies.append(item)
    supplies.sort(
        key=lambda item: (
            bool(location and _same_region(location, item.location)),
            item.quantity_kg >= quantity_kg if quantity_kg else True,
            item.created_at,
        ),
        reverse=True,
    )
    return listing, processors, supplies[:5]


def get_dashboard_recommendations(user):
    recommendations = {
        "role": user.role,
        "farmer_listings": [],
        "processors": [],
        "requirements": [],
        "insights": [],
        "supplies": [],
        "products": [],
    }

    if user.role == "farmer":
        listings = WasteListing.query.filter_by(seller_id=user.id, status="available").all()
        for listing in listings:
            recommendations["farmer_listings"].append({
                "listing": listing,
                "processors": match_processors_for_waste(listing, limit=3),
                "requirements": match_requirements_for_waste(listing, limit=3),
                "insights": get_waste_insights(listing.title, listing.category),
            })
    elif user.role in {"processor", "buyer"}:
        profile = ProcessorProfile.query.filter_by(user_id=user.id).first()
        if profile:
            for material in profile.materials_required.split(","):
                material = material.strip()
                if material:
                    listing, _processors, supplies = _matches_for_material(
                        material, profile.location, profile.min_purchase_kg
                    )
                    recommendations["supplies"].extend(supplies)
        if user.role == "buyer":
            requirements = BulkRequirement.query.filter_by(buyer_id=user.id, status="open").all()
            for requirement in requirements:
                recommendations["supplies"].extend(
                    item["listing"] for item in match_waste_for_requirement(requirement, limit=5)
                )
        unique_supplies = {listing.id: listing for listing in recommendations["supplies"]}
        recommendations["supplies"] = list(unique_supplies.values())[:8]
    elif user.role == "manufacturer":
        products = Product.query.filter_by(manufacturer_id=user.id).all()
        for product in products:
            _listing, _processors, supplies = _matches_for_material(
                product.source_waste, user.location
            )
            recommendations["supplies"].extend(supplies)
        recommendations["supplies"] = list(
            {listing.id: listing for listing in recommendations["supplies"]}.values()
        )[:8]
    elif user.role == "consumer":
        products = Product.query.order_by(Product.created_at.desc()).all()
        regional_materials = set()
        for listing in WasteListing.query.filter_by(status="available").all():
            if _same_region(user.location, listing.location):
                regional_materials.update(_keywords(f"{listing.title} {listing.category}"))
        recommendations["products"] = sorted(
            products,
            key=lambda product: bool(
                regional_materials & _keywords(f"{product.source_waste} {product.name}")
            ),
            reverse=True,
        )[:8]

    return recommendations
