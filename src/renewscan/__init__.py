"""renewscan: compare a subscription site's public pages with US auto-renewal rule text you select.

Not legal advice; findings are possible gaps to review.
"""

__version__ = "0.1.0"

from .model import Finding, ScanResult, Severity  # noqa: E402
from .scan import scan  # noqa: E402

__all__ = ["__version__", "scan", "ScanResult", "Finding", "Severity"]
