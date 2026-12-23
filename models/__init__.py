"""All table classes, imported here so create_all sees every one."""

from models.user import User, LoginSession, Profile, ApiToken
from models.catalog import Restaurant, Dish
from models.cart import Cart, CartItem
from models.order import OrderPreview, Order, OrderItem
from models.group import GroupCart, GroupMember
from models.chat import ChatMessage, GenieState

__all__ = [
    "User", "LoginSession", "Profile", "ApiToken",
    "Restaurant", "Dish",
    "Cart", "CartItem",
    "OrderPreview", "Order", "OrderItem",
    "GroupCart", "GroupMember",
    "ChatMessage", "GenieState",
]
