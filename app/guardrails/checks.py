"""Diet and allergen guardrails. All callers use these functions; prompts are never enough."""

from app.enums import Diet
from app.errors import ServiceError


def normalize_allergens(items: list[str] | None) -> list[str]:
    return sorted({str(item).strip().lower() for item in (items or []) if str(item).strip()})


def diet_allows(diet: str | Diet, dish) -> bool:
    value = Diet(diet) if not isinstance(diet, Diet) else diet
    if value is Diet.NONVEG:
        return True
    if value is Diet.VEG:
        return dish.veg_type == "veg"
    if value is Diet.JAIN:
        return bool(dish.jain_friendly)
    if value is Diet.EGGETARIAN:
        return dish.veg_type in ("veg", "egg")
    return False


def allergen_flags(allergens: list[str] | None, dish) -> list[str]:
    """Return the user's allergens found in this dish. 'egg' also matches veg_type egg."""
    wanted = set(normalize_allergens(allergens))
    dish_allergens = set(normalize_allergens(dish.allergens))
    flags = wanted & dish_allergens
    if "egg" in wanted and dish.veg_type == "egg":
        flags.add("egg")
    return sorted(flags)


def check_dish_allowed(diet: str | Diet, allergens: list[str] | None, dish) -> None:
    flags = allergen_flags(allergens, dish)
    if flags:
        raise ServiceError(
            "ALLERGEN_BLOCKED",
            f"Dish {dish.id} ({dish.name}) contains blocked allergen: {', '.join(flags)}.",
        )
    if not diet_allows(diet, dish):
        raise ServiceError(
            "DIET_RESTRICTED",
            f"Dish {dish.id} ({dish.name}) does not match diet '{Diet(diet).value}'.",
        )
