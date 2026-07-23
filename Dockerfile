FROM odoo:19.0

USER root

COPY config/odoo.conf /etc/odoo/odoo.conf
COPY config/odoo.prod.conf /etc/odoo/odoo.prod.conf
COPY medical_base /mnt/extra-addons/medical_base
COPY medical_import_management /mnt/extra-addons/medical_import_management
COPY medical_import_routing /mnt/extra-addons/medical_import_routing
COPY medical_import_approval_gate /mnt/extra-addons/medical_import_approval_gate
COPY medical_expiry_management /mnt/extra-addons/medical_expiry_management
COPY medical_sales_control /mnt/extra-addons/medical_sales_control
COPY medical_landed_cost_automation /mnt/extra-addons/medical_landed_cost_automation
COPY medical_crm /mnt/extra-addons/medical_crm
COPY globalheal_finance_control /mnt/extra-addons/globalheal_finance_control
COPY globalheal_system_test /mnt/extra-addons/globalheal_system_test
COPY medical_website /mnt/extra-addons/medical_website
COPY third_party_addons/odoomates_accounting /mnt/third-party-addons
COPY docker/odoo-entrypoint.sh /usr/local/bin/medical-odoo-entrypoint

RUN chown -R odoo:odoo /etc/odoo/odoo.conf /etc/odoo/odoo.prod.conf /mnt/extra-addons /mnt/third-party-addons \
    && chmod 755 /usr/local/bin/medical-odoo-entrypoint

USER odoo
