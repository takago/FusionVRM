"""Compatibility alias for the relocated adapter."""
import sys
from fusionvrm.job_adapters import motion as _adapter
sys.modules[__name__] = _adapter
