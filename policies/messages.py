"""Translate tool failures only at the conversation boundary."""


def friendly(error):
    for key, message in {
        "UNDO_UNAVAILABLE": "There is no recent personal cart edit I can undo.",
        "BUDGET_EXCEEDED": "That exceeds your budget. Would you like a cheaper option?",
        "ALLERGEN_CONFLICT": "That dish conflicts with your allergy settings.",
        "ETA_EXCEEDED": "That dish would arrive too late. Should I find a faster option?",
        "DIET_VIOLATION": "That dish does not fit your diet.",
        "CART_CHANGED": "Your cart changed. Please review it again.",
        "confirmation": "That approval is no longer valid. Please preview your cart again.",
        "One restaurant": "Your cart already has another restaurant. Review it before switching.",
        "Empty cart": "Your cart is empty.",
    }.items():
        if key.casefold() in error.casefold():
            return message
    return "I couldn't complete that request. Please check your cart before retrying."
