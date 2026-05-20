import time
import random
from functools import wraps
from typing import Callable, Any, Optional

from utils.logger import logger
from utils.circuit_breaker import CircuitBreaker


def with_exponential_backoff(
    max_retries: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    exponential_base: float = 2.0,
    jitter: bool = True,
    exceptions: tuple = (Exception,),
):
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs) -> Any:
            last_exception = None

            for attempt in range(max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e

                    if attempt == max_retries:
                        logger.error(f"{func.__name__} failed after {max_retries + 1} attempts: {e}")
                        raise

                    delay = min(base_delay * (exponential_base ** attempt), max_delay)

                    if jitter:
                        delay = delay * (0.5 + random.random() * 0.5)

                    logger.warning(
                        f"{func.__name__} attempt {attempt + 1} failed: {e}. "
                        f"Retrying in {delay:.2f}s..."
                    )
                    time.sleep(delay)

            raise last_exception

        return wrapper
    return decorator


def with_circuit_breaker(
    circuit_breaker: CircuitBreaker,
    fallback: Optional[Callable] = None,
    exceptions: tuple = (Exception,),
):
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs) -> Any:
            if not circuit_breaker.can_execute():
                if fallback:
                    logger.warning(f"Circuit breaker open, using fallback for {func.__name__}")
                    return fallback(*args, **kwargs)
                raise RuntimeError(f"Circuit breaker open for {func.__name__}")

            try:
                result = func(*args, **kwargs)
                circuit_breaker.record_success()
                return result
            except exceptions as e:
                circuit_breaker.record_failure()
                raise

        return wrapper
    return decorator


class ApiClient:
    def __init__(
        self,
        name: str = "api_client",
        max_retries: int = 3,
        base_delay: float = 1.0,
        circuit_breaker: Optional[CircuitBreaker] = None,
    ):
        self.name = name
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.circuit_breaker = circuit_breaker or CircuitBreaker()

    def request(
        self,
        func: Callable,
        *args,
        exceptions: tuple = (Exception,),
        fallback: Any = None,
        **kwargs,
    ) -> Any:
        if not self.circuit_breaker.can_execute():
            if fallback is not None:
                logger.warning(f"[{self.name}] Circuit breaker open, returning fallback")
                return fallback
            raise RuntimeError(f"[{self.name}] Circuit breaker is open")

        last_exception = None

        for attempt in range(self.max_retries + 1):
            try:
                result = func(*args, **kwargs)
                self.circuit_breaker.record_success()
                return result
            except exceptions as e:
                last_exception = e

                if attempt == self.max_retries:
                    self.circuit_breaker.record_failure()
                    logger.error(f"[{self.name}] Request failed after {self.max_retries + 1} attempts: {e}")
                    if fallback is not None:
                        return fallback
                    raise

                delay = self.base_delay * (2 ** attempt)
                delay = min(delay, 30.0)
                delay = delay * (0.5 + random.random() * 0.5)

                logger.warning(
                    f"[{self.name}] Attempt {attempt + 1} failed: {e}. "
                    f"Retrying in {delay:.2f}s..."
                )
                time.sleep(delay)

        if fallback is not None:
            return fallback
        raise last_exception