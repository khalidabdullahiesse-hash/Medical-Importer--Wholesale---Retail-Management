import logging

from . import models


_logger = logging.getLogger(__name__)


def _post_init_hook(env):
    """Apply FEFO to categories explicitly marked as medical."""
    fefo_strategy = env.ref("product_expiry.removal_fefo")
    categories = env["product.category"].search(
        [
            ("is_medical_category", "=", True),
            ("removal_strategy_id", "!=", fefo_strategy.id),
        ]
    )
    categories.write({"removal_strategy_id": fefo_strategy.id})
    _logger.info("Applied FEFO removal strategy to %s medical categories", len(categories))
