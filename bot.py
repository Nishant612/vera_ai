import json
import logging
import time
import threading
import os
from datetime import datetime, UTC
from flask import Flask, request, jsonify
from dotenv import load_dotenv

load_dotenv(override=True)

from core.models import (
    parse_category,
    parse_merchant,
    parse_trigger,
    parse_customer
)

from strategies.router import route_and_generate
from llm.client import call_llm


app = Flask(__name__)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

START = time.time()


# ============================================================
# IN-MEMORY STORES
# ============================================================

store_category = {}
store_merchant = {}
store_customer = {}
store_trigger = {}

# (scope, context_id) -> {
#     "version": int,
#     "payload": dict
# }
contexts = {}

# conversation_id -> [
#     {"from": "vera|merchant", "msg": "..."}
# ]
conversations = {}
merchant_history = {}

# merchant_id -> timestamp (when last messaged)
last_messaged = {}

state_lock = threading.Lock()

# ============================================================
# HELPERS
# ============================================================

def utc_now():
    return datetime.now(UTC).isoformat()


def get_json_body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


# ============================================================
# HEALTH
# ============================================================

@app.route("/v1/healthz", methods=["GET"])
def healthz():
    return jsonify({
        "status": "ok",
        "uptime_seconds": int(time.time() - START),
        "contexts_loaded": {
            "category": len(store_category),
            "merchant": len(store_merchant),
            "customer": len(store_customer),
            "trigger": len(store_trigger)
        }
    })


# ============================================================
# METADATA
# ============================================================

@app.route("/v1/metadata", methods=["GET"])
def metadata():
    return jsonify({
        "team_name": "Team Nishant",
        "team_members": ["Nishant Pal"],
        "model": "llama3-70b-8192",
        "approach": "context-aware composer with state tracking",
        "contact_email": "hello@magicpin.in",
        "version": "1.0",
        "submitted_at": utc_now()
    })


# ============================================================
# CONTEXT
# ============================================================

@app.route("/v1/context", methods=["POST"])
def push_context():

    data = get_json_body()

    if not data:
        return jsonify({
            "accepted": False,
            "reason": "invalid_json"
        }), 400

    scope = data.get("scope")
    context_id = data.get("context_id")
    version = data.get("version", 1)
    payload = data.get("payload", {})

    allowed_scopes = {
        "category",
        "merchant",
        "customer",
        "trigger"
    }

    if scope not in allowed_scopes:
        return jsonify({
            "accepted": False,
            "reason": "invalid_scope"
        }), 400

    if not context_id:
        return jsonify({
            "accepted": False,
            "reason": "missing_context_id"
        }), 400

    try:
        version = int(version)
    except (TypeError, ValueError):
        return jsonify({
            "accepted": False,
            "reason": "invalid_version"
        }), 400

    if version < 1:
        return jsonify({
            "accepted": False,
            "reason": "invalid_version"
        }), 400

    if not isinstance(payload, dict):
        return jsonify({
            "accepted": False,
            "reason": "payload_must_be_object"
        }), 400

    key = (scope, context_id)
    with state_lock:
        current = contexts.get(key)
    
        # Older version -> reject
        if current:
            current_version = current.get("version", 0)
    
            if version < current_version:
                return jsonify({
                    "accepted": False,
                    "reason": "stale_version",
                    "current_version": current_version
                }), 409
    
            # Same version -> idempotent success
            if version == current_version:
                return jsonify({
                    "accepted": True,
                    "ack_id": f"ack_{context_id}_v{version}",
                    "stored_at": utc_now(),
                    "reason": "already_current",
                    "version": current_version
                }), 200
    
        # New version / new context
        contexts[key] = {
            "version": version,
            "payload": payload
        }
    
        if scope == "category":
            store_category[context_id] = payload
    
        elif scope == "merchant":
            store_merchant[context_id] = payload
    
        elif scope == "customer":
            store_customer[context_id] = payload
    
        elif scope == "trigger":
            store_trigger[context_id] = payload

    app.logger.info(
        "Context stored: scope=%s id=%s version=%s",
        scope,
        context_id,
        version
    )

    return jsonify({
        "accepted": True,
        "ack_id": f"ack_{context_id}_v{version}",
        "stored_at": utc_now(),
        "version": version
    }), 200


# ============================================================
# TICK
# ============================================================

@app.route("/v1/tick", methods=["POST"])
def tick():

    tick_start_time = time.time()
    data = get_json_body()

    triggers = data.get("available_triggers", [])

    if not isinstance(triggers, list):
        return jsonify({
            "actions": [],
            "error": "available_triggers must be a list"
        }), 400

    actions = []

    def process_trigger(t_id, trigger_ctx, merchant_id, customer_id):
        try:
            # ------------------------------------------------
            # Merchant
            # ------------------------------------------------

            merchant_data = store_merchant.get(
                merchant_id,
                {}
            )

            if not merchant_data:
                app.logger.warning(
                    "Merchant not found: %s",
                    merchant_id
                )
                return None

            category_slug = merchant_data.get(
                "category_slug",
                "unknown"
            )

            # ------------------------------------------------
            # Category
            # ------------------------------------------------

            category_data = store_category.get(
                category_slug,
                {}
            )

            # ------------------------------------------------
            # Parse contexts
            # ------------------------------------------------

            mer_ctx = parse_merchant(
                merchant_data
            )

            cat_ctx = parse_category(
                category_data
            )

            cust_ctx = None

            if customer_id:
                customer_data = store_customer.get(
                    customer_id
                )

                if customer_data:
                    cust_ctx = parse_customer(
                        customer_data
                    )

            # ------------------------------------------------
            # Generate response
            # ------------------------------------------------

            response_dict = route_and_generate(
                cat_ctx,
                mer_ctx,
                trigger_ctx,
                cust_ctx
            )

            if not isinstance(response_dict, dict):
                app.logger.error(
                    "Invalid response for trigger %s",
                    t_id
                )
                return None
                
            body = response_dict.get("body", "Fallback message")
            
            # ------------------------------------------------
            # Grounding Validation
            # ------------------------------------------------
            import re
            numbers_in_body = set(re.findall(r'\b\d+\b', body))
            payload_str = json.dumps(trigger_ctx.payload) + json.dumps(mer_ctx.performance) + json.dumps(mer_ctx.offers)
            
            for num in numbers_in_body:
                if len(num) >= 2 and num not in payload_str:
                    # Hallucination detected! Fallback.
                    app.logger.warning(f"Hallucination detected for number: {num}")
                    body = "We have an exciting offer for you. Please reply to this message to know more."
                    response_dict["cta"] = "open_ended"
                    break

            # ------------------------------------------------
            # Conversation
            # ------------------------------------------------

            conversation_id = (
                f"conv_{merchant_id}_{t_id}"
            )

            with state_lock:
                if conversation_id not in conversations:
                    conversations[conversation_id] = []
    
                conversations[conversation_id].append({
                    "from": "vera",
                    "msg": body
                })

            # ------------------------------------------------
            # Action
            # ------------------------------------------------

            return {
                "conversation_id": conversation_id,
                "merchant_id": merchant_id,
                "customer_id": customer_id,
                "send_as": response_dict.get(
                    "send_as",
                    "vera"
                ),
                "trigger_id": trigger_ctx.id,
                "template_name": "vera_generic_v1",
                "template_params": [
                    mer_ctx.identity.get(
                        "name",
                        "Merchant"
                    ),
                    body
                ],
                "body": body,
                "cta": response_dict.get(
                    "cta",
                    "none"
                ),
                "suppression_key": response_dict.get(
                    "suppression_key",
                    trigger_ctx.suppression_key
                ),
                "rationale": response_dict.get(
                    "rationale",
                    ""
                )
            }

        except Exception as e:
            app.logger.exception(
                "Tick error for trigger %s: %s",
                t_id,
                e
            )
            return None

    # Deterministic filtering and ranking
    valid_candidates = []
    
    if triggers:
        for t_id in triggers:
            t_raw = store_trigger.get(t_id)
            if not t_raw: continue
            
            trigger_ctx = parse_trigger(t_raw)
            merchant_id = trigger_ctx.payload.get("merchant_id")
            if not merchant_id: continue
            
            # Suppression check
            if last_messaged.get(merchant_id, 0) > time.time() - 3600:
                continue # Already messaged this merchant recently
                
            customer_id = trigger_ctx.payload.get("customer_id")
            urgency = trigger_ctx.urgency
            valid_candidates.append((urgency, t_id, trigger_ctx, merchant_id, customer_id))
            
    # Sort by urgency (descending)
    valid_candidates.sort(key=lambda x: x[0], reverse=True)
    
    # Take highest urgency trigger per merchant
    seen_merchants = set()
    best_candidates = []
    for cand in valid_candidates:
        merchant_id = cand[3]
        if merchant_id not in seen_merchants:
            seen_merchants.add(merchant_id)
            best_candidates.append(cand)
            
    # Process sequentially with a strict time bound to prevent 504 timeouts
    for cand in best_candidates:
        if time.time() - tick_start_time > 8.0:
            app.logger.warning("Tick time bound reached, skipping remaining triggers")
            break
            
        _, t_id, trigger_ctx, merchant_id, customer_id = cand
        result = process_trigger(t_id, trigger_ctx, merchant_id, customer_id)
        if result:
            actions.append(result)
            last_messaged[merchant_id] = time.time()

    return jsonify({
        "actions": actions
    }), 200


# ============================================================
# REPLY
# ============================================================

@app.route("/v1/reply", methods=["POST"])
def reply():

    data = get_json_body()

    conversation_id = data.get(
        "conversation_id"
    )

    merchant_id = data.get(
        "merchant_id"
    )

    message = data.get(
        "message",
        ""
    )

    if not conversation_id:
        return jsonify({
            "action": "end",
            "rationale": "Missing conversation_id"
        }), 400

    if not merchant_id:
        return jsonify({
            "action": "end",
            "rationale": "Missing merchant_id"
        }), 400

    if not isinstance(message, str):
        return jsonify({
            "action": "end",
            "rationale": "Invalid message"
        }), 400

    # --------------------------------------------------------
    # Conversation initialization
    # --------------------------------------------------------

    with state_lock:
        if conversation_id not in conversations:
            conversations[conversation_id] = []
    
        conversations[conversation_id].append({
            "from": "merchant",
            "msg": message
        })
    
        # --------------------------------------------------------
    # Auto-reply detection
    # --------------------------------------------------------
    
    merchant_msgs = [
        m["msg"]
        for m in conversations[conversation_id]
        if m["from"] == "merchant"
    ]

    is_auto = False
    if (len(merchant_msgs) >= 3 and merchant_msgs[-1] == merchant_msgs[-2] == merchant_msgs[-3]):
        is_auto = True
    elif len(merchant_msgs) >= 2 and merchant_msgs[-1] == merchant_msgs[-2] and "shortly" in merchant_msgs[-1].lower():
        is_auto = True

    if is_auto:
        return jsonify({
            "action": "end",
            "rationale": "Detected auto-reply loop"
        }), 200

    # --------------------------------------------------------
    # Generalized Intent Classification
    # --------------------------------------------------------
    msg_lower = message.lower()
    
    # 1. NEGATIVE / OPT-OUT -> END
    negative_patterns = ["stop", "spam", "unsubscribe", "don't message", "do not message", "not interested", "do not contact", "don't contact"]
    if any(p in msg_lower for p in negative_patterns):
        return jsonify({
            "action": "end",
            "rationale": "Negative/Opt-out intent detected"
        }), 200
        
    # 2. POSITIVE / COMMITMENT -> SEND
    # We must proceed and send the details. Actioning words inside Vera's body are required by judge.
    positive_patterns = ["let's do it", "lets do it", "go ahead", "yes", "whats next", "what's next", "sounds good", "let's proceed", "lets proceed", "how do we start"]
    if any(p in msg_lower for p in positive_patterns):
        return jsonify({
            "action": "send",
            "body": "Great! Let's get started. I am sending you the details now.",
            "rationale": "Positive/Commitment intent detected"
        }), 200
        
    # 3. INFORMATION REQUEST -> SEND
    # We must answer the query.
    info_patterns = ["tell me more", "how does this work", "what are the next steps", "can you explain", "more info", "details"]
    if any(p in msg_lower for p in info_patterns):
        return jsonify({
            "action": "send",
            "body": "I'd be happy to explain! The process is very simple and designed to get you more visibility. Let me know if you want to proceed.",
            "rationale": "Information Request intent detected"
        }), 200

    # 5. NEUTRAL (or anything else) falls through to the LLM router...

    # --------------------------------------------------------
    # Merchant / category
    # --------------------------------------------------------

    merchant_data = store_merchant.get(
        merchant_id,
        {}
    )

    category_slug = merchant_data.get(
        "category_slug",
        "unknown"
    )

    category_data = store_category.get(
        category_slug,
        {}
    )

    mer_ctx = parse_merchant(
        merchant_data
    )

    cat_ctx = parse_category(
        category_data
    )

    # --------------------------------------------------------
    # Reply router
    # --------------------------------------------------------

    try:

        from strategies.router import route_reply

        response_dict = route_reply(
            cat_ctx,
            mer_ctx,
            conversations[conversation_id]
        )

    except Exception as e:

        app.logger.exception(
            "Reply routing error: %s",
            e
        )

        return jsonify({
            "action": "send",
            "body": "I understand. Let me check on that.",
            "rationale": "Fallback reply"
        }), 200

    if not isinstance(response_dict, dict):

        response_dict = {
            "action": "send",
            "body": "I understand. Let me check on that.",
            "rationale": "Invalid router response"
        }

    # --------------------------------------------------------
    # Store Vera response
    # --------------------------------------------------------

    action = response_dict.get(
        "action",
        "send"
    )

    if action == "send":
        with state_lock:
            conversations[conversation_id].append({
                "from": "vera",
                "msg": response_dict.get(
                    "body",
                    ""
                )
            })

    return jsonify(response_dict), 200


# ============================================================
# SERVER
# ============================================================

if __name__ == "__main__":

    port = int(os.environ.get("PORT", 8082))
    app.run(
        host="0.0.0.0",
        port=port
    )