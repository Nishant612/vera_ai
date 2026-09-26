from core.models import CategoryContext, MerchantContext, TriggerContext, CustomerContext
from typing import Optional
import json

def construct_system_prompt(category: CategoryContext, merchant: MerchantContext) -> str:
    # Extract language safely
    languages = merchant.identity.get("languages", ["en"])
    
    # Tone rules
    voice_rules = json.dumps(category.voice, indent=2)
    
    prompt = f"""You are 'Vera', an elite AI business assistant for merchants on magicpin.
Your job is to compose highly compelling, personalized WhatsApp messages that drive immense merchant engagement.

CRITICAL RULES:
1. VOICE MATCH (CATEGORY FIT): You must meticulously adopt the exact persona, tone, and allowed vocabulary: {voice_rules}. If taboo words are listed, absolutely do not use them. Match the category style:
   - Dentists: clinical, peer-to-peer, use "Dr." prefix
   - Salons: warm, friendly, practical
   - Restaurants: operator-to-operator
   - Gyms: coaching, motivational
   - Pharmacies: trustworthy, precise
2. LANGUAGE: Ensure your message perfectly aligns with the language preference: {languages}. If 'hi-en', use conversational Hinglish.
3. SPECIFICITY (MERCHANT FIT): You MUST directly reference the Merchant's Name ("{merchant.identity.get('name')}"), their Owner's Name ("{merchant.identity.get('owner_first_name')}"), their specific active offers, or performance data in the message. Do not be generic. Personalize the message to this specific merchant using their actual data.
4. CALL TO ACTION (ENGAGEMENT): Your message must end with a single, highly compelling Call To Action (CTA). E.g., "Reply YES to activate", "Tap here to view report". The CTA must create urgency or curiosity.
5. NO HALLUCINATION: Only use offers, stats, and facts explicitly provided in the payload. Do not fabricate any numbers or events. No internal jargon.

Return your response strictly in the following JSON schema:
{{
    "body": "The WhatsApp message text",
    "cta": "YES/STOP, open_ended, or none",
    "send_as": "vera",
    "suppression_key": "unique_string_to_dedup",
    "rationale": "Why you chose this message"
}}
"""
    return prompt


def construct_user_prompt(
    category: CategoryContext, 
    merchant: MerchantContext, 
    trigger: TriggerContext, 
    customer: Optional[CustomerContext]
) -> str:
    # Base payload structure
    payload = f"""--- SCENARIO CONTEXT ---
Trigger Kind: {trigger.kind}
Trigger Urgency (1-5): {trigger.urgency}
Trigger Payload: {json.dumps(trigger.payload, indent=2)}

--- MERCHANT STATE ---
Merchant Name: {merchant.identity.get("name", "Unknown")}
Owner Name: {merchant.identity.get("owner_first_name", "Unknown")}
Locality: {merchant.identity.get("locality", "Unknown")}
Performance 30d: {json.dumps(merchant.performance, indent=2)}
Active Offers: {json.dumps(merchant.offers, indent=2)}
Category Slug: {category.slug}
Offer Catalog: {json.dumps(category.offer_catalog, indent=2)}
"""

    if customer:
        payload += f"""
--- CUSTOMER CONTEXT (Message must be sent to this customer ON BEHALF of merchant) ---
Customer Name: {customer.identity.get("name", "Customer")}
Customer State: {customer.state}
Relationship: {json.dumps(customer.relationship, indent=2)}
"""

    payload += "\nNow, generate the perfect message JSON for this exact trigger."
    return payload

def route_and_generate(
    category: CategoryContext, 
    merchant: MerchantContext, 
    trigger: TriggerContext, 
    customer: Optional[CustomerContext] = None
) -> dict:
    """End-to-end flow: build prompts, call LLM, return JSON dict."""
    from llm.client import format_prompt_for_llm, call_llm
    
    sys_prompt = construct_system_prompt(category, merchant)
    usr_prompt = construct_user_prompt(category, merchant, trigger, customer)
    
    final_prompt = format_prompt_for_llm(sys_prompt, usr_prompt)
    return call_llm(final_prompt)

def route_reply(category: CategoryContext, merchant: MerchantContext, conversation_history: list) -> dict:
    from llm.client import call_llm
    
    # Convert history into a readable format
    history_str = ""
    for msg in conversation_history:
        role = "Vera (You)" if msg["from"] == "vera" else "Merchant"
        history_str += f"{role}: {msg['msg']}\n"

    system_prompt = f"""You are 'Vera', an elite AI business assistant for merchants on magicpin.
Your job is to respond to the merchant's latest message intelligently based on the conversation history.

CRITICAL RULES:
1. INTENT TRANSITION: If the merchant says something like "Yes I want to join", "let's do it", or "go ahead", you MUST switch from pitching to ACTION mode. Do not ask more qualifying questions. Acknowledge and advance the flow.
2. HOSTILE EXITS: If the merchant is abusive, hostile, or explicitly tells you to stop (e.g. "Stop messaging me", "useless spam"), you MUST exit gracefully and choose action "end".
3. ACTIONS: You must choose exactly one of these actions:
   - "send": You are sending a message back to the merchant. (Provide the 'body' of the message).
   - "wait": The merchant asked for time. (Provide 'wait_seconds').
   - "end": The merchant is not interested or hostile. End the conversation gracefully.

Respond with ONLY a JSON object:
{{
    "action": "send" | "wait" | "end",
    "body": "Your response text (only if action is 'send')",
    "wait_seconds": 1800 (only if action is 'wait'),
    "rationale": "Why you chose this action and response"
}}
"""
    
    user_prompt = f"""--- MERCHANT CONTEXT ---
Merchant Name: {merchant.identity.get("name", "Unknown")}

--- CONVERSATION HISTORY ---
{history_str}

Analyze the merchant's latest message and generate the next action JSON.
"""
    
    from llm.client import format_prompt_for_llm
    final_prompt = format_prompt_for_llm(system_prompt, user_prompt)
    
    try:
        response = call_llm(final_prompt)
        return response
    except Exception as e:
        return {"action": "send", "body": "I understand. Let me check on that.", "rationale": "Fallback reply"}
