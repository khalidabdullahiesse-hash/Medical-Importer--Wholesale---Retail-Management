FROM odoo:19.0

USER root

COPY config/odoo.conf /etc/odoo/odoo.conf
COPY medical_base /mnt/extra-addons/medical_base
COPY medical_import_management /mnt/extra-addons/medical_import_management
COPY medical_import_routing /mnt/extra-addons/medical_import_routing
COPY medical_import_approval_gate /mnt/extra-addons/medical_import_approval_gate
COPY medical_expiry_management /mnt/extra-addons/medical_expiry_management
COPY medical_sales_control /mnt/extra-addons/medical_sales_control
COPY medical_crm /mnt/extra-addons/medical_crm
COPY third_party_addons/odoomates_accounting /mnt/third-party-addons

RUN chown -R odoo:odoo /etc/odoo/odoo.conf /mnt/extra-addons /mnt/third-party-addons

USER odoo
