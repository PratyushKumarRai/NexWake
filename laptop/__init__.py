"""
Remote PC: Laptop Client GUI Application Package
"""
# Note: do not eagerly import laptop.app here to prevent runpy RuntimeWarning when running `python -m laptop.app`
__all__ = ["LaptopDashboardWindow", "run_app"]

def __getattr__(name: str):
    if name in ("LaptopDashboardWindow", "run_app"):
        from laptop.app import LaptopDashboardWindow, run_app
        return locals()[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
