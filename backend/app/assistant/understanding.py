"""Deterministic language understanding for the Inventra assistant.

This layer turns a user message into a structured `Understanding`. It never
reads business data and never calls an external service, so it works when
Groq is unavailable.

What it decides
---------------
* Social acts (greeting, thanks, small talk).
* Whether the message asks Inventra to perform a business action. A write
  request is an imperative sentence that starts with an action verb. Negated
  sentences, questions, and analytical sentences that merely contain an
  action word (for example the noun "record") are not write requests.
* Analytical intents (data quality, configuration explanation, validation
  rules, recommendations, general analysis) and the read-only intents
  (risk, forecast, planning, purchase orders, inventory, valuation, what-if).
* References: pronouns ("it", "this record"), ordinals ("the second one"),
  and ambiguous phrases ("the other one").
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

INTENT_ORDER = [
    "transactions",
    "risk",
    "forecast",
    "planning",
    "purchase_orders",
    "inventory",
    "valuation",
    "scenario",
]
ANALYTIC_INTENTS = {"data_quality", "general_analysis", "config_explain", "validation_rules", "recommendation"}

# Words that never identify an inventory item on their own.
STOPWORDS = {
    "the", "and", "for", "of", "with", "item", "items", "stock", "inventory", "quantity",
    "level", "levels", "order", "orders", "purchase", "forecast", "risk", "planning",
    "demand", "our", "what", "about", "how", "much", "many", "need", "buy", "current",
    "show", "tell", "me", "is", "are", "do", "we", "have", "high", "low", "product",
    "products", "material", "materials", "new", "old", "one", "ones", "this", "that",
    "please", "can", "you", "its", "it", "reorder", "supplier", "cost", "value",
    "record", "records", "data", "quality", "named", "called",
}

# A sentence is a write request only if it starts with one of these verbs,
# optionally after a politeness prefix such as "please" or "can you".
WRITE_VERBS = (
    r"(create|place|approve|cancel|delete|remove|update|change|modify|edit|raise|issue|receive|"
    r"record|book|submit|add|set|correct|fix|adjust|reduce|increase|archive|deactivate|activate|"
    r"write off|post)"
)
WRITE_PREFIX = (
    r"^(?:(?:please|kindly|now|just)\s+|"
    r"(?:can|could|would|will)\s+(?:you|we|i)\s+(?:please\s+)?|"
    r"(?:go ahead and|i want you to|i need you to|i'd like you to|i would like you to|we need you to)\s+)*"
)
_WRITE_SENTENCE = re.compile(WRITE_PREFIX + WRITE_VERBS + r"\b")

_PATTERNS = {
        "transactions": re.compile(
        r"\b(transactions?|transaction history|transaction records?|"
        r"adjustment history|adjustments?|inventory movements?|stock movements?)\b"
    ),
    "thanks": re.compile(r"\b(thanks|thank you|thx|ty|cheers|appreciate it|much appreciated)\b"),
    "farewell": re.compile(r"\b(bye|goodbye|good ?bye|see you|see ya|cya|that's all|thats all|that is all|no more questions)\b"),
    "acknowledgement": re.compile(
        r"^(ok|okay|k|great|cool|nice|perfect|got it|understood|makes sense|alright|sounds good|awesome|sure|yes|yep|yeah)[.!]?$"
    ),
    "how_are_you": re.compile(r"\bhow (are|r) (you|u)\b|\bhow'?s it going\b|\bhow do you do\b"),
    "capabilities": re.compile(
        r"\bwhat can you do\b|\bwhat do you do\b|\bcapabilit\w*\b|\bwhat (are|can) (your|you) (features|abilities)\b"
        r"|\bhow (can|do|should) (you|i|we) (help|use)\b|^help\b|\bhelp me\b$|\bhow do i use\b"
    ),
    "identity": re.compile(r"\bwho are you\b|\bwhat are you\b|\bwhat is inventra\b"),
    "reassurance": re.compile(
        r"\b(not asking you to|not asking (for|to)|do not (change|modify|delete|update|edit|alter)|"
        r"don't (change|modify|delete|update|edit|alter)|nothing (will|should) (be )?(changed|modified|deleted)|"
        r"without changing|no changes? (are|is) (needed|required))\b"
    ),
    "risk": re.compile(
        r"\b(risks?|risky|at risk|shortages?|short|running out|run out|runs out|out of stock|stock ?out|"
        r"reorder|re-order|replenish\w*|restock\w*|low stock|critical|overstock\w*|enough|sufficient\w*|"
        r"buy more|purchase more|order more|need to (buy|purchase|order)|do we need|should we (buy|order|purchase)|"
        r"how much (to )?(buy|order|purchase)|reorder quantity|order quantity|suggested order|quantity to order|"
        r"cover|coverage|days of cover|running low)\b"
    ),
    # Strong risk wording. "Replenishment" alone is not enough to ask for a risk report.
        "risk_strong": re.compile(
        r"\b(risks?|risky|at risk|shortages?|running out|run out|runs out|out of stock|stock ?out|low stock|"
        r"critical|overstock\w*|enough|sufficient\w*|buy more|purchase more|order more|need to (buy|purchase|order)|"
        r"do we need|should we (buy|order|purchase)|how much (to )?(buy|order|purchase)|reorder quantity|"
        r"order quantity|suggested order|quantity to order|running low|days of cover|stock cover)\b"
),
    "forecast": re.compile(
        r"\b(forecasts?|forecasting|predict\w*|projections?|future demand|expected demand|"
        r"next (three |3 )?(months?|periods?)|demand (trend|outlook)|how much will (we|i) (use|need|consume))\b"
    ),
    "planning": re.compile(r"\b(planning|planned|overrides?|overridden|adjusted demand|final demand|adjustments?)\b"),
    "purchase_orders": re.compile(
        r"\b(purchase orders?|pos|po|outstanding orders?|open orders?|on order|incoming|deliver\w*|delivery|"
        r"suppliers?|supplied by|received|ordered quantity|order status)\b"
    ),
    "inventory": re.compile(
        r"\b(stock|on hand|on-hand|available|availability|reserved|quantity|how many|how much|inventory|details?|"
        r"lead time|safety stock|reorder level|category|unit cost|price|position|levels?|balance|do we have|have we got)\b"
    ),
    "summary": re.compile(
        r"\b(all items|all inventory|all products|every item|overview|summary|full inventory|inventory position|"
        r"stock position|current inventory|our inventory|everything|list (all|the)? ?(items|products|inventory)|"
        r"show (me )?(the )?inventory|what do we have|stock levels?)\b"
    ),
    "valuation": re.compile(r"\b(value|valuation|worth|total cost|stock value|inventory value)\b"),
    "scenario": re.compile(
        r"\b(what if|what happens if|scenario|simulat\w*|sensitivity|increase\w*|decrease\w*|drop\w*|"
        r"reduc\w*|grow\w*|rise\w*|spike\w*|surge\w*|go up|go down)\b|\d+(?:\.\d+)?\s*(?:%|percent)\b"
    ),
    "explain": re.compile(
        r"\b(why|explain|explanation|how (is|was|did) (that|it|this) (calculated|computed)|how do you calculate|"
        r"breakdown|reasoning|based on what|how calculated)\b"
    ),
    # Analytical intents: questions about the quality and meaning of a record.
    "data_quality": re.compile(
        r"\b(data[- ]?quality|quality|valid|validity|invalid|placeholder|incomplete|suspicious|missing|"
        r"unreliab\w*|reliab\w*|inconsisten\w*|plausib\w*|sanity|anomal\w*|corrupt\w*|bad data|"
        r"data problems?|problems?|issues?|wrong|errors?)\b"
    ),
    "general_analysis": re.compile(r"\b(analy[sz]e|analysis|assess\w*|review|audit|inspect|examine|evaluate|diagnose|investigate)\b"),
    "config_explain": re.compile(
        r"\b(lead time|safety stock|reorder level|unit cost|unit of measure|category|reserved|configured|"
        r"configuration|settings?|zero)\b"
    ),
    "validation_rules": re.compile(
        r"\b(validat\w*|rules?|administrator|admin|governance|should be checked|should be reviewed|"
        r"what should (be )?(checked|validated|reviewed))\b"
    ),
    "recommendation": re.compile(
        r"\b(recommend\w*|what changes?|what (should|would) (you|we|i) (change|do|suggest)|suggest\w*|advice|"
        r"next steps?|how should (we|i|an administrator) handle)\b"
    ),
    "forecast_accuracy": re.compile(
        r"\b(forecast|prediction)s? (accuracy|vs\.?|versus|against) (actual|actuals|real)|"
        r"\b(compare|comparison)\b.*\b(forecast|predicted)\b.*\b(actual|consumption)\b|"
        r"\bactual\b.*\bcompar\w*\b.*\b(forecast|predicted)\b"
    ),
    "supplier_performance": re.compile(
        r"\bsupplier (performance|rating|score|reliability|scorecard)\b|\bon[- ]time delivery\b"
    ),
    "pronoun": re.compile(
        r"\b(it|its|it's|that one|this one|that item|this item|that product|this product|that material|"
        r"this material|the same one|the same item|the same product|the previous one|the last one|"
        r"the previous item|that|this|(?:the|this|that) (?:inventory )?(?:record|entry))\b"
    ),
    "ambiguous_reference": re.compile(r"\b(the other (one|item|product)|another one)\b"),
    "ordinal": re.compile(r"\b(first|second|third|fourth|fifth|last)\s+(one|item|product|record|material|entry|result)\b"),
    "compare": re.compile(r"\b(compare|comparison|versus|vs\.?|difference between)\b"),
    "percent": re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|percent)"),
}

ORDINALS = {"first": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4, "last": -1}

CONFIG_FIELDS = [
    ("lead time", "lead_time_days"),
    ("safety stock", "safety_stock"),
    ("reorder level", "reorder_level"),
    ("unit cost", "unit_cost"),
    ("unit of measure", "unit_of_measure"),
    ("category", "category"),
    ("reserved", "reserved_quantity"),
]


@dataclass
class Understanding:
    social: str | None = None            # greeting | thanks | farewell | acknowledgement | how_are_you | capabilities | identity | reassurance
    greeting_with_request: bool = False  # e.g. "Hi, what is the risk on fabric?"
    write_request: bool = False
    unsupported: str | None = None       # forecast_accuracy | supplier_performance
    intents: list[str] = field(default_factory=list)
    explain: bool = False
    uses_pronoun: bool = False
    ambiguous_reference: bool = False
    ordinal: int | None = None           # 0-based position in the last list; -1 means the last one
    compare: bool = False                # asks to compare two or more items
    risk_strong: bool = False
    percent_change: float | None = None
    config_field: str | None = None      # canonical field named in a configuration question
    text: str = ""
    cleaned: str = ""


def normalise(message: str) -> str:
    text = message.replace("\u2019", "'").replace("\u2018", "'")
    return re.sub(r"\s+", " ", text).strip()


def _has(name: str, text: str) -> bool:
    return bool(_PATTERNS[name].search(text))


def is_write_request(text: str) -> bool:
    """True only when a sentence starts with an action verb (an imperative request).

    Negated sentences ("Do not change..."), questions ("Should we..."),
    statements ("I am not asking you to change...") and analytical sentences
    that merely contain an action word ("the inventory record") are not requests.
    """
    for sentence in re.split(r"[.!?;\n]+", text.lower()):
        candidate = sentence.strip()
        if candidate and _WRITE_SENTENCE.match(candidate):
            return True
    return False


def understand(message: str) -> Understanding:
    raw = normalise(message)
    text = raw.lower()
    result = Understanding(text=raw)

    greeting_match = re.match(
        r"^(hi+|hello|hey+|hiya|howdy|greetings|good (morning|afternoon|evening|day)|"
        r"assalam(?:u)?\s*(?:o)?\s*alaikum|salam)\b[\s,!.]*",
        text,
    )
    remainder = text[greeting_match.end():].strip() if greeting_match else text
    remainder = re.sub(r"^(there|team|again|inventra)[\s,!.]*", "", remainder).strip()

    if greeting_match and not remainder:
        result.social = "greeting"
        return result

    if greeting_match:
        result.greeting_with_request = True
    result.cleaned = remainder or text

    # Social acts apply only when the whole message is social.
    if _has("acknowledgement", remainder):
        result.social = "acknowledgement"
        return result
    if _has("farewell", remainder) and not _has("risk", remainder) and not _has("inventory", remainder):
        result.social = "farewell"
        return result
    if _has("thanks", remainder) and not any(_has(k, remainder) for k in ("risk", "forecast", "planning", "purchase_orders", "inventory", "summary")):
        result.social = "thanks"
        return result
    if _has("how_are_you", remainder) and len(remainder.split()) <= 6:
        result.social = "how_are_you"
        return result
    if _has("capabilities", remainder):
        result.social = "capabilities"
        return result
    if _has("identity", remainder) and len(remainder.split()) <= 6:
        result.social = "identity"
        return result

    if _has("forecast_accuracy", remainder):
        result.unsupported = "forecast_accuracy"
    elif _has("supplier_performance", remainder):
        result.unsupported = "supplier_performance"

    result.write_request = is_write_request(remainder) and "what if" not in remainder

    intents = [name for name in INTENT_ORDER if _has(name, remainder)]
    analytic = []
    # Transaction-history questions must not be routed as planning demand
    # merely because they mention adjustments.
    if "transactions" in intents:
        intents = [i for i in intents if i != "planning"]
    for name in ("data_quality", "general_analysis", "config_explain", "validation_rules", "recommendation"):
        if _has(name, remainder):
            analytic.append(name)
        result.explain = _has("explain", remainder)

    result.risk_strong = _has("risk_strong", remainder)

    # A requested "recommended action" is part of a stock-risk
    # report, not a separate analytical recommendation request.
    if (
        result.risk_strong
        and "recommendation" in analytic
        and re.search(
            r"\brecommended (?:replenishment )?actions?\b",
            remainder,
        )
    ):
        analytic.remove("recommendation")

    # A configuration question is only a configuration question
    # when it asks for an explanation.
    if "config_explain" in analytic and not (result.explain or "why" in remainder):
        analytic.remove("config_explain")

    # Strong stock-risk requests take priority over incidental
    # configuration terms such as lead time and reorder level.
    if result.risk_strong and "config_explain" in analytic:
        analytic.remove("config_explain")

    intents.extend(analytic)

    if analytic:
        # Analytical questions are answered from the item's stored values. Incidental
        # words ("replenishment calculations", "inventory record") must not pull in
        # unrelated stock-risk or inventory-summary output.
        if not result.risk_strong:
            intents = [i for i in intents if i != "risk"]
        intents = [i for i in intents if i not in ("inventory", "summary")]
    else:
        # "inventory" is a generic word; drop it when a more specific intent exists.
        if "inventory" in intents and len(intents) > 1:
            intents.remove("inventory")
        if _has("summary", remainder) and "inventory" not in intents:
            intents.append("inventory")

    result.intents = intents
    result.uses_pronoun = _has("pronoun", remainder)
    result.ambiguous_reference = _has("ambiguous_reference", remainder)

    ordinal = _PATTERNS["ordinal"].search(remainder)
    if ordinal:
        result.ordinal = ORDINALS[ordinal.group(1)]

        # Comparing two measurements of one item is not an item comparison.
    metric_terms = (
        "lead time",
        "stock cover",
        "days of cover",
        "available stock",
        "reorder point",
        "safety stock",
        "reserved stock",
        "on hand",
    )
    is_metric_comparison = (
        sum(term in remainder for term in metric_terms) >= 2
    )

    result.compare = (
        _has("compare", remainder)
        and result.unsupported is None
        and not is_metric_comparison
    )

    for phrase, canonical in CONFIG_FIELDS:
        if phrase in remainder:
            result.config_field = canonical
            break

    pct = _PATTERNS["percent"].search(remainder)
    if pct:
        result.percent_change = float(pct.group(1))
        if re.search(r"\b(decrease|drop|reduc|fall|decline|go down|lower)\w*", remainder):
            result.percent_change = -result.percent_change

    # Reassurance ("I am not asking you to change anything") with no other request.
    if not result.write_request and not intents and _has("reassurance", remainder):
        result.social = "reassurance"

    return result


def find_item_tokens(text: str, codes_and_names: list[tuple[int, str, str]]):
    """Return (full_match_ids, partial_scores) for item codes and names in text.

    `codes_and_names` is a list of (item_id, item_code, item_name).
    """
    lowered = text.lower()
    full: list[int] = []
    partial: dict[int, int] = {}

    def boundary(term: str) -> re.Pattern:
        return re.compile(r"(?<![a-z0-9])" + re.escape(term.lower()) + r"(?![a-z0-9])")

    for item_id, code, name in codes_and_names:
        if boundary(code).search(lowered) or boundary(name).search(lowered):
            full.append(item_id)
            continue
        words = [w for w in re.findall(r"[a-z0-9]+", name.lower()) if len(w) >= 3 and w not in STOPWORDS]
        hits = sum(1 for w in set(words) if boundary(w).search(lowered))
        if hits:
            partial[item_id] = hits

    return full, partial