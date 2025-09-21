import functools
import time


def timer_decorator(func):
    """
    A decorator that prints the execution time of the function it decorates.
    """

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        """
        Wrapper function to time the execution.
        """
        start_time = time.time()
        try:
            result = func(*args, **kwargs)
            return result
        finally:
            end_time = time.time()
            print(f"Function {func.__name__} took {end_time - start_time:.4f} seconds to execute.")

    return wrapper
