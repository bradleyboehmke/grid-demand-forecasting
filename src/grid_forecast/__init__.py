"""Day-ahead hourly electricity demand forecasts for six U.S. grid operators."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("grid-forecast")
except PackageNotFoundError:  # imported from src/ without installing, as in Colab
    __version__ = "0.0.0+src"
