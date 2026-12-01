import json
import os

from google import genai
from google.genai import types

from models import WASTE_CATEGORIES
from services.recommendations import get_waste_insights

DISCLAIMER = (
    "These opportunities are indicative pathways only and require local quality, "
    "safety, regulatory, and economic assessment before use."
)
CLAIM_REMINDER = (
    "Keep environmental and performance claims truthful, specific, and verifiable; "
    "only publish claims supported by evidence."
)


def _client():
    if not os.environ.get("GEMINI_API_KEY"):
        return None
    return genai.Client()


def _model_name():
    return os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")


def _as_string_list(value, default):
    if not isinstance(value, list):
        return list(default)
    return [str(item).strip() for item in value if str(item).strip()]


def _category(value, fallback):
    candidate = str(value or "").strip()
    if candidate in WASTE_CATEGORIES:
        return candidate
    if fallback in WASTE_CATEGORIES:
        return fallback
    return "Crop Residues"


def _parse_response(response):
    text = getattr(response, "text", None)
    if not text:
        raise ValueError("Gemini returned an empty response.")
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("Gemini response must be a JSON object.")
    return parsed


def _waste_fallback(waste_text, language):
    insights = get_waste_insights(waste_text, "")
    category = _category(insights.get("category"), "")
    identified_material = waste_text.strip() or "Unidentified agricultural residue"
    if language == "Tamil":
        quality = [
            "ஈரப்பதத்தை கட்டுப்படுத்தி, மழையிலிருந்து பாதுகாத்து சேமிக்கவும்.",
            "மண், பிளாஸ்டிக் மற்றும் பிற மாசுகளை பிரிக்கவும்.",
            "பாதுகாப்பான கையாளுதலுக்கான உள்ளூர் வழிகாட்டுதல்களைப் பின்பற்றவும்.",
        ]
    elif language == "Hindi":
        quality = [
            "नमी नियंत्रित रखें और सामग्री को बारिश से बचाकर रखें।",
            "मिट्टी, प्लास्टिक और अन्य संदूषण को अलग करें।",
            "सुरक्षित हैंडलिंग के लिए स्थानीय दिशानिर्देशों का पालन करें।",
        ]
    else:
        quality = [
            insights["quality_tips"][0],
            "Separate soil, plastic, chemical, and other contaminants before processing.",
            "Use suitable protective equipment and follow local safe-handling guidance.",
        ]
    return {
        "identified_material": identified_material,
        "category": category,
        "confidence_note": "Based on text description" if waste_text else "General agricultural residue guidance",
        "potential_applications": insights["potential_products"],
        "processing_methods": insights["processing_methods"],
        "target_industries": insights["target_industries"],
        "quality_considerations": quality,
        "disclaimer": DISCLAIMER,
        "source": "rule_based_fallback",
    }


def analyze_waste_opportunity(
    waste_text="", image_bytes=None, mime_type=None, language="English"
):
    """Return indicative reuse opportunities, falling back to the local pathway graph."""
    if not os.environ.get("GEMINI_API_KEY"):
        return _waste_fallback(waste_text, language)

    prompt = (
        "Analyze this agricultural waste for a circular-economy marketplace. "
        "Use the supplied image to identify the material when present, and use the "
        "text as context. Never claim certainty beyond the evidence. Return only a "
        "JSON object with keys identified_material (string), category (one of "
        f"{WASTE_CATEGORIES}), confidence_note (string), potential_applications "
        "(string array), processing_methods (string array), target_industries "
        "(string array), quality_considerations (string array covering moisture, "
        "contamination, and handling), and disclaimer (string). Respond in "
        f"{language}. Description: {waste_text or 'No text description provided.'}"
    )
    try:
        client = _client()
        contents = [prompt]
        if image_bytes:
            contents.append(
                types.Part.from_bytes(
                    data=image_bytes,
                    mime_type=mime_type or "image/jpeg",
                )
            )
        result = _parse_response(
            client.models.generate_content(
                model=_model_name(),
                contents=contents,
                config=types.GenerateContentConfig(response_mime_type="application/json"),
            )
        )
        fallback = _waste_fallback(waste_text, language)
        quality = _as_string_list(result.get("quality_considerations"), fallback["quality_considerations"])
        quality_text = " ".join(quality).casefold()
        for topic, guidance in (
            ("moisture", "Assess moisture and drying requirements before processing."),
            ("contamination", "Check for soil, plastic, chemical, or other contamination."),
            ("handling", "Follow safe local handling and storage practices."),
        ):
            if topic not in quality_text:
                quality.append(guidance)
        return {
            "identified_material": str(result.get("identified_material") or fallback["identified_material"]),
            "category": _category(result.get("category"), fallback["category"]),
            "confidence_note": str(result.get("confidence_note") or "AI-assisted estimate; verify material locally."),
            "potential_applications": _as_string_list(result.get("potential_applications"), fallback["potential_applications"]),
            "processing_methods": _as_string_list(result.get("processing_methods"), fallback["processing_methods"]),
            "target_industries": _as_string_list(result.get("target_industries"), fallback["target_industries"]),
            "quality_considerations": quality,
            "disclaimer": str(result.get("disclaimer") or DISCLAIMER),
            "source": "gemini_ai",
        }
    except Exception:
        return _waste_fallback(waste_text, language)


def _marketing_fallback(product_name, source_waste, target_audience, key_features, language):
    name = product_name.strip() or "Circular Choice"
    waste = source_waste.strip() or "agricultural by-products"
    audience = target_audience.strip() or "conscious buyers and local businesses"
    features = key_features.strip() or "thoughtfully made using recovered agricultural material"
    if language == "Tamil":
        tagline = "வளர்ச்சிக்கு புதிய வழி, கழிவிலிருந்து மதிப்பு."
        description = f"{name} என்பது {waste} மூலம் உருவாக்கப்பட்ட ஒரு பயனுள்ள தேர்வு. {features}. {audience} பயன்பாட்டிற்கு ஏற்றது."
        social = f"{name} மூலம் அறுவடையின் மீதிப்பொருளுக்கு புதிய மதிப்பு! {features}. #{name.replace(' ', '')} #சுழற்சிப்பொருளாதாரம்"
        packaging = f"{name} | {waste} மூலம் உருவாக்கப்பட்டது. மறுபயன்பாட்டை ஆதரிக்கவும்."
        reminder = "சுற்றுச்சூழல் மற்றும் செயல்திறன் கூற்றுகள் உண்மையானவை, குறிப்பானவை, ஆதாரத்தால் சரிபார்க்கக்கூடியவை என்பதை உறுதிப்படுத்தவும்."
    elif language == "Hindi":
        tagline = "कृषि अवशेषों से नई उपयोगिता।"
        description = f"{name}, {waste} से बना एक उपयोगी विकल्प। {features}. {audience} के लिए उपयुक्त।"
        social = f"{name} के साथ कृषि अवशेषों को नया मूल्य दें! {features}. #{name.replace(' ', '')} #चक्रीयअर्थव्यवस्था"
        packaging = f"{name} | {waste} से बनाया गया। संसाधनों के पुनः उपयोग का समर्थन करें।"
        reminder = "पर्यावरण और प्रदर्शन संबंधी दावे सच्चे, विशिष्ट और सत्यापन योग्य रखें; केवल प्रमाणित दावे प्रकाशित करें।"
    else:
        tagline = "A new purpose for every harvest."
        description = f"Meet {name}, a practical product made using {waste}. {features}. Designed for {audience} who value useful materials and thoughtful sourcing."
        social = f"Give agricultural by-products a new purpose with {name}. {features}. Discover a more circular choice. #CropWasteExchange #CircularEconomy #{name.replace(' ', '')}"
        packaging = f"{name}\nMade using {waste}.\nA practical choice that supports material reuse."
        reminder = CLAIM_REMINDER
    return {
        "brand_names": [f"{name} Green", f"ReHarvest {name}", f"EarthLoop {name}"],
        "tagline": tagline,
        "product_description": description,
        "social_media_post": social,
        "packaging_copy": packaging,
        "target_customers": [part.strip() for part in audience.split(",") if part.strip()] or [audience],
        "claim_reminder": reminder,
        "source": "template_fallback",
    }


def generate_marketing_kit(
    product_name,
    source_waste,
    target_audience="",
    key_features="",
    language="English",
):
    """Generate an evidence-conscious product marketing kit or local template."""
    if not os.environ.get("GEMINI_API_KEY"):
        return _marketing_fallback(
            product_name, source_waste, target_audience, key_features, language
        )
    prompt = (
        "Create a truthful, non-exaggerated marketing kit for a sustainable finished "
        "product to list on an agricultural circular-economy marketplace. Do not "
        "invent certifications, measured environmental impacts, or unsupported "
        "performance claims. Return JSON with brand_names (exactly 3 strings), "
        "tagline, product_description (persuasive e-commerce copy), social_media_post "
        "(ready to share with relevant hashtags), packaging_copy (concise circular "
        "economy label), target_customers (string array), and claim_reminder. "
        f"Write all content in {language}. Product: {product_name}. "
        f"Source agricultural waste: {source_waste}. "
        f"Target customers: {target_audience or 'not specified'}. "
        f"Key features: {key_features or 'not specified'}."
    )
    try:
        client = _client()
        result = _parse_response(
            client.models.generate_content(
                model=_model_name(),
                contents=prompt,
                config=types.GenerateContentConfig(response_mime_type="application/json"),
            )
        )
        fallback = _marketing_fallback(
            product_name, source_waste, target_audience, key_features, language
        )
        brand_names = _as_string_list(result.get("brand_names"), fallback["brand_names"])[:3]
        brand_names.extend(fallback["brand_names"][len(brand_names):])
        return {
            "brand_names": brand_names,
            "tagline": str(result.get("tagline") or fallback["tagline"]),
            "product_description": str(result.get("product_description") or fallback["product_description"]),
            "social_media_post": str(result.get("social_media_post") or fallback["social_media_post"]),
            "packaging_copy": str(result.get("packaging_copy") or fallback["packaging_copy"]),
            "target_customers": _as_string_list(result.get("target_customers"), fallback["target_customers"]),
            "claim_reminder": str(result.get("claim_reminder") or CLAIM_REMINDER),
            "source": "gemini_ai",
        }
    except Exception:
        return _marketing_fallback(
            product_name, source_waste, target_audience, key_features, language
        )
