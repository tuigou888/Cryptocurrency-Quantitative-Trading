import weakref
from enum import Enum
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional

from utils.logger import logger


class EventType(Enum):
    TICK = "tick"
    SIGNAL = "signal"
    ORDER_FILLED = "order_filled"
    ORDER_REJECTED = "order_rejected"
    RISK_ALERT = "risk_alert"
    POSITION_OPENED = "position_opened"
    POSITION_CLOSED = "position_closed"
    STRATEGY_START = "strategy_start"
    STRATEGY_STOP = "strategy_stop"
    ERROR = "error"


@dataclass
class Event:
    event_type: EventType
    data: dict = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)


class _HandlerWrapper:
    """Wrapper that handles both bound methods and plain callables.

    For bound methods, stores a weak reference to the object plus the method name,
    allowing proper equality comparison and automatic cleanup when the object is GC'd.
    For plain functions/lambdas, stores the callable directly.
    """

    def __init__(self, handler: Callable):
        self._handler = handler
        self._obj_ref: Optional[weakref.ref] = None
        self._method_name: Optional[str] = None
        self._is_bound_method = False

        # Detect bound methods: they have __self__ and __func__
        if hasattr(handler, "__self__") and hasattr(handler, "__func__"):
            self._is_bound_method = True
            self._obj_ref = weakref.ref(handler.__self__)
            self._method_name = handler.__name__

    def __call__(self, *args, **kwargs):
        if self._is_bound_method:
            obj = self._obj_ref() if self._obj_ref else None
            if obj is None:
                return  # Object was garbage collected, skip silently
            method = getattr(obj, self._method_name, None)
            if method is None:
                return  # Method no longer exists
            return method(*args, **kwargs)
        return self._handler(*args, **kwargs)

    def __eq__(self, other):
        if not isinstance(other, _HandlerWrapper):
            return False
        # Compare bound methods by object identity + method name
        if self._is_bound_method and other._is_bound_method:
            self_obj = self._obj_ref() if self._obj_ref else None
            other_obj = other._obj_ref() if other._obj_ref else None
            return (self_obj is other_obj) and (self._method_name == other._method_name)
        # Compare plain callables directly
        return self._handler == other._handler

    def __hash__(self):
        if self._is_bound_method:
            obj = self._obj_ref() if self._obj_ref else None
            return hash((id(obj), self._method_name))
        return hash(self._handler)

    def is_alive(self) -> bool:
        """Check if the wrapped handler is still valid."""
        if not self._is_bound_method:
            return True
        obj = self._obj_ref() if self._obj_ref else None
        return obj is not None

    def __repr__(self):
        if self._is_bound_method:
            obj = self._obj_ref() if self._obj_ref else None
            return f"<HandlerWrapper bound={obj.__class__.__name__}.{self._method_name}>"
        return f"<HandlerWrapper func={self._handler}>"


class EventBus:
    MAX_HANDLERS_WARNING = 100

    def __init__(self):
        self._handlers: dict[EventType, list[_HandlerWrapper]] = {}

    def subscribe(self, event_type: EventType, handler: Callable):
        if event_type not in self._handlers:
            self._handlers[event_type] = []

        wrapper = _HandlerWrapper(handler)

        # Prevent duplicate subscriptions
        if wrapper in self._handlers[event_type]:
            return

        self._handlers[event_type].append(wrapper)

        total = self.handler_count()
        if total > self.MAX_HANDLERS_WARNING:
            logger.warning(
                f"EventBus handler count ({total}) exceeds {self.MAX_HANDLERS_WARNING}. "
                f"Possible memory leak - check for missing unsubscribe calls."
            )

    def unsubscribe(self, event_type: EventType, handler: Callable):
        if event_type not in self._handlers:
            return

        wrapper = _HandlerWrapper(handler)
        self._handlers[event_type] = [
            h for h in self._handlers[event_type] if h != wrapper
        ]

    def publish(self, event: Event):
        handlers = self._handlers.get(event.event_type, [])

        # Clean up dead weak references before publishing
        alive_handlers = []
        for h in handlers:
            if h.is_alive():
                alive_handlers.append(h)
            else:
                logger.debug(f"Removing dead handler for {event.event_type}")

        if len(alive_handlers) != len(handlers):
            self._handlers[event.event_type] = alive_handlers

        for handler in alive_handlers:
            try:
                handler(event)
            except Exception as e:
                logger.error(f"Event handler error for {event.event_type}: {e}")

    def clear(self):
        self._handlers.clear()

    def handler_count(self) -> int:
        """Return total number of registered handlers across all event types."""
        return sum(len(handlers) for handlers in self._handlers.values())

    def handler_count_for(self, event_type: EventType) -> int:
        """Return number of handlers for a specific event type."""
        return len(self._handlers.get(event_type, []))
