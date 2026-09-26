from dataclasses import dataclass, field
from typing import List, Dict, Optional, Literal, Any
from datetime import datetime

# ==========================================
# CATEGORY CONTEXT MODELS
# ==========================================

@dataclass
class OfferTemplate:
    # Just a string in the brief, but we could structure it. We'll stick to strings if it's a list of strings.
    # The brief shows: offer_catalog: list[str] essentially (e.g., "Dental Cleaning @ ₹299")
    pass

@dataclass
class VoiceProfile:
    # Tone, allowed vocabulary, taboos
    # We will just parse the dict into this
    pass

@dataclass
class PeerStats:
    avg_rating: float = 0.0
    avg_reviews: int = 0
    avg_ctr: float = 0.0

@dataclass
class CategoryContext:
    slug: str
    offer_catalog: List[str] = field(default_factory=list)
    voice: Dict[str, Any] = field(default_factory=dict)
    peer_stats: Dict[str, Any] = field(default_factory=dict)
    digest: List[Dict[str, Any]] = field(default_factory=list)
    patient_content_library: List[Dict[str, Any]] = field(default_factory=list)
    seasonal_beats: List[Dict[str, Any]] = field(default_factory=list)
    trend_signals: List[Dict[str, Any]] = field(default_factory=list)

# ==========================================
# MERCHANT CONTEXT MODELS
# ==========================================

@dataclass
class MerchantIdentity:
    name: str = ""
    place_id: str = ""
    locality: str = ""
    city: str = ""
    verified: bool = False
    languages: str = "en"  # default to English

@dataclass
class MerchantSubscription:
    status: str = "inactive"
    days_remaining: int = 0
    plan: str = "Free"

@dataclass
class PerformanceSnapshot:
    views: int = 0
    calls: int = 0
    directions: int = 0
    ctr: float = 0.0
    # Include other metrics as a catch-all
    raw_data: Dict[str, Any] = field(default_factory=dict)

@dataclass
class CustomerAggregate:
    active_count: int = 0
    lapsed_count: int = 0
    retention_pct: float = 0.0

@dataclass
class MerchantContext:
    merchant_id: str
    identity: Dict[str, Any] = field(default_factory=dict)
    subscription: Dict[str, Any] = field(default_factory=dict)
    performance: Dict[str, Any] = field(default_factory=dict)
    offers: List[str] = field(default_factory=list)
    conversation_history: List[Dict[str, Any]] = field(default_factory=list)
    customer_aggregate: Dict[str, Any] = field(default_factory=dict)
    signals: List[str] = field(default_factory=list)

# ==========================================
# TRIGGER CONTEXT MODELS
# ==========================================

@dataclass
class TriggerContext:
    id: str
    scope: Literal["merchant", "customer"]
    kind: str
    source: Literal["external", "internal"]
    payload: Dict[str, Any]
    urgency: int
    suppression_key: str
    expires_at: str

# ==========================================
# CUSTOMER CONTEXT MODELS
# ==========================================

@dataclass
class CustomerContext:
    customer_id: str
    merchant_id: str
    identity: Dict[str, Any] = field(default_factory=dict)
    relationship: Dict[str, Any] = field(default_factory=dict)
    state: Literal["new", "active", "lapsed_soft", "lapsed_hard", "churned"] = "new"
    preferences: Dict[str, Any] = field(default_factory=dict)
    consent: Dict[str, Any] = field(default_factory=dict)

# ==========================================
# FACTORY FUNCTIONS FOR SECURE INSTANTIATION
# ==========================================
def parse_category(data: dict) -> CategoryContext:
    """Safely parse category dict."""
    return CategoryContext(
        slug=str(data.get("slug", "unknown")),
        offer_catalog=data.get("offer_catalog", []),
        voice=data.get("voice", {}),
        peer_stats=data.get("peer_stats", {}),
        digest=data.get("digest", []),
        patient_content_library=data.get("patient_content_library", []),
        seasonal_beats=data.get("seasonal_beats", []),
        trend_signals=data.get("trend_signals", [])
    )

def parse_merchant(data: dict) -> MerchantContext:
    """Safely parse merchant dict."""
    return MerchantContext(
        merchant_id=str(data.get("merchant_id", "unknown")),
        identity=data.get("identity", {}),
        subscription=data.get("subscription", {}),
        performance=data.get("performance", {}),
        offers=data.get("offers", []),
        conversation_history=data.get("conversation_history", []),
        customer_aggregate=data.get("customer_aggregate", {}),
        signals=data.get("signals", [])
    )

def parse_trigger(data: dict) -> TriggerContext:
    """Safely parse trigger dict."""
    return TriggerContext(
        id=str(data.get("id", "unknown")),
        scope=data.get("scope", "merchant"),
        kind=str(data.get("kind", "unknown")),
        source=data.get("source", "internal"),
        payload=data.get("payload", {}),
        urgency=int(data.get("urgency", 1)),
        suppression_key=str(data.get("suppression_key", "")),
        expires_at=str(data.get("expires_at", ""))
    )

def parse_customer(data: Optional[dict]) -> Optional[CustomerContext]:
    """Safely parse customer dict."""
    if not data:
        return None
    return CustomerContext(
        customer_id=str(data.get("customer_id", "unknown")),
        merchant_id=str(data.get("merchant_id", "unknown")),
        identity=data.get("identity", {}),
        relationship=data.get("relationship", {}),
        state=data.get("state", "new"),
        preferences=data.get("preferences", {}),
        consent=data.get("consent", {})
    )
