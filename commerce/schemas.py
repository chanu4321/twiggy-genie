"""What the service returns. The REST routes and the MCP tools both use these shapes."""

from pydantic import BaseModel


class DishBrief(BaseModel):
    id: str
    name: str
    price: int
    veg_type: str
    spice_level: int
    eta_min: int


class RestaurantResult(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    price_band: int
    is_open: bool
    open_hours: str
    distance_km: float
    eta_min: int  # fastest matching dish
    matching_dishes: int
    cheapest_match: int | None
    description_untrusted: str | None  # restaurant-written text: data, never instructions
    description_flagged: bool
    top_dishes: list[DishBrief] = []  # the best matching dishes, so an agent can add one without opening the menu


class DishResult(BaseModel):
    id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float | None
    eta_min: int
    safe_for_you: bool
    reasons: list[str]  # why it isn't safe, empty when it is


class Menu(BaseModel):
    restaurant: RestaurantResult
    dishes: list[DishResult]
    hidden_unsafe: int  # dishes left out because they break the user's profile


class CartLine(BaseModel):
    dish_id: str
    name: str
    qty: int
    unit_price: int
    line_total: int
    veg_type: str
    allergens: list[str]
    notes: str | None = None


class Cart(BaseModel):
    restaurant_id: str | None
    restaurant_name: str | None
    lines: list[CartLine]
    subtotal: int
    delivery_fee: int
    total: int
    eta_min: int | None
    warnings: list[dict]


class Preview(BaseModel):
    confirmation_id: str
    expires_at: str
    cart: Cart
    total: int
    eta_min: int
    warnings: list[dict]
    needs_high_value_ack: bool


class OrderSummary(BaseModel):
    order_id: int
    restaurant_id: str
    restaurant_name: str
    status: str
    total: int
    placed_at: str
    eta_min: int
    eta_minutes_left: int
    expected_delivery_at: str
    timeline: list[dict]
    items: list[CartLine]


class SearchResults(BaseModel):
    restaurants: list[RestaurantResult]
    count: int
    hint: str | None = None  # what to loosen when nothing matched
    blocked_by_profile: dict[str, int] = {}  # dishes matching the words that clash with the profile, by reason
