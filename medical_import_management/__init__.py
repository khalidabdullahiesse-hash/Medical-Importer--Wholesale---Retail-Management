from . import models


def pre_init_hook(env):
    """Preserve legacy PPB catalog records no longer loaded by the manifest."""
    env.cr.execute(
        """
        UPDATE ir_model_data
           SET noupdate = TRUE
         WHERE module = %s
           AND model = 'product.template'
        """,
        ["medical_import_management"],
    )
