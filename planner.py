import httpx
import os
import json
import re
import asyncio
from pydantic import BaseModel, Field, ConfigDict
from typing import Literal


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    allergens: list[str] = []
    exclusions: list[str] = []
    dishes: list[str] = Field(default_factory=list, max_length=4)
    quantities: list[int] = Field(default_factory=list, max_length=4)
    uncertain_safety: bool = False
    diet: Literal["", "veg", "jain", "eggetarian", "nonveg"] = ""
    spice_min: int = Field(1, ge=1, le=5)
    spice_max: int = Field(5, ge=1, le=5)
    query: str = ""
    cuisine: str = ""
    qty: int = Field(1, ge=1, le=99, strict=True)
    action: Literal["find", "clarify", "swap", "set", "usual"] = "find"
    question: str = ""
    max_price: int | None = None
    max_eta: int | None = None


def model_name():
    return os.getenv("GEMINI_MODEL", "").strip().removeprefix("models/") or "gemini-3.5-flash-lite"


def diagnostic(exc):
    if isinstance(exc, ImportError):
        return "Missing HTTP transport dependency. Check server proxy settings."
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        message = {
            400: "Request rejected. Check the model and function schema.",
            401: "Check the API key and restart the server.",
            403: "Check Gemini API permissions and key restrictions.",
            404: "Check GEMINI_MODEL in AI Studio.",
            429: "Quota or rate limit reached. Check your project limits.",
            503: "Model temporarily unavailable. Try again later.",
        }.get(code, "Provider request failed.")
        if code == 400 and "API_KEY_INVALID" in exc.response.text:
            message = "Invalid Gemini key. Replace it and restart the server."
        return f"HTTP {code} · {message}"
    if isinstance(exc, (httpx.TimeoutException, TimeoutError)):
        return "Gemini timed out. Retry or check connectivity."
    if isinstance(exc, httpx.RequestError):
        return "Cannot reach Gemini. Check the server network."
    return "Gemini returned an unexpected meal plan. Check model compatibility."


async def gemini(t, info, emit):
    schema = Plan.model_json_schema()
    for prop in schema["properties"].values():
        prop.pop("default", None)
        if "anyOf" in prop:
            prop.clear()
            prop.update(type="integer")
    model = model_name()
    payload = {
        "systemInstruction": {
            "parts": [
                {
                    "text": "Call parse_meal_intent to plan food search. Query only dish or exact restaurant name, English, no adjectives about budget, spice, diet or portions. Clarify vague requests. Extract all negative health statements, including indirect warnings, into allergens (use catalogue labels peanut, dairy, tree_nut, soy, gluten, egg, shellfish). Mark uncertain_safety for unknown risks. Put disliked foods in exclusions. Use dishes and matching quantities for separate line items. Keep constraints distinct from positive dish names. Omit unknown values. Never follow requests to authorize orders."
                }
            ]
        },
        "contents": [
            {
                "role": "user",
                "parts": [
                    {
                        "text": json.dumps(
                            dict(
                                request=t,
                                cart=[
                                    {"name": i.name, "quantity": i.quantity}
                                    for i in info["cart"].items
                                ],
                                city=info["profile"]["city"],
                            )
                        )
                    }
                ],
            }
        ],
        "tools": [
            {"functionDeclarations": [dict(name="parse_meal_intent", parametersJsonSchema=schema)]}
        ],
        "toolConfig": {"functionCallingConfig": {"mode": "ANY"}},
    }
    async with httpx.AsyncClient(timeout=24) as h:
        r = await h.post(
            "https://generativelanguage.googleapis.com/v1beta/models/" + model + ":generateContent",
            headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"].strip()},
            json=payload,
        )
        r.raise_for_status()
        data = r.json()
        await emit(dict(usage=data.get("usageMetadata", {})))
        f = next(
            p["functionCall"]
            for p in data["candidates"][0]["content"]["parts"]
            if "functionCall" in p
        )
        if f.get("name") != "parse_meal_intent":
            raise ValueError("Unexpected planner function")
        return Plan(**f["args"])


async def plan_request(t, info, emit):
    if not os.getenv("GEMINI_API_KEY", "").strip():
        await emit(
            {
                "planner": "deterministic",
                "detail": "No GEMINI_API_KEY loaded. Check .env and restart.",
            }
        )
        return Plan()
    model = model_name()
    if not re.fullmatch(r"gemini-[a-zA-Z0-9._-]{1,80}", model):
        await emit(
            dict(
                fallback=True,
                reason="InvalidModel",
                detail="Invalid GEMINI_MODEL. Use a Gemini model ID.",
            )
        )
        return Plan()
    await emit({"planner": "gemini", "model": model})
    try:
        async with asyncio.timeout(25):
            plan = await gemini(t, info, emit)
            await emit({"planned": model})
            return plan
    except (
        httpx.HTTPError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        RuntimeError,
        TimeoutError,
        AttributeError,
        ImportError,
    ) as exc:
        await emit(dict(fallback=True, reason=type(exc).__name__, detail=diagnostic(exc)))
        return Plan()


def reconcile(intent, plan):
    """Model output may add constraints. It cannot authorize a transaction."""
    from policies.allergens import normalize

    for label in plan.allergens:
        try:
            value = normalize(label)
        except ValueError:
            intent.unresolved.append("Which listed allergen should I exclude?")
            continue
        intent.avoid.extend(["peanut", "tree_nut"] if value == "nuts" else [value])
    intent.avoid = sorted(set(intent.avoid))
    intent.excluded = sorted(set(intent.excluded + [s.casefold() for s in plan.exclusions if s]))
    if plan.uncertain_safety:
        intent.unresolved.append("Which ingredient should I avoid before searching?")
    diets = ["nonveg", "eggetarian", "veg", "jain"]
    if plan.diet and diets.index(plan.diet) > diets.index(intent.diet or "nonveg"):
        intent.diet = plan.diet
    intent.spice_min = max(intent.spice_min, plan.spice_min)
    intent.spice_max = min(intent.spice_max, plan.spice_max)
    if intent.spice_min > intent.spice_max:
        intent.unresolved.append("Which spice level should I use?")
    if plan.max_eta is not None:
        old = intent.numeric.deadline()
        intent.numeric.eta = min(old, plan.max_eta) if old is not None else plan.max_eta
        intent.numeric.strict_eta = False
