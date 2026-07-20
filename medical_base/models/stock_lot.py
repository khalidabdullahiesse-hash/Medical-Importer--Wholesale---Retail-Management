from odoo import fields, models


class StockLot(models.Model):
    _inherit = "stock.lot"

    manufacturing_date = fields.Date()
    supplier_batch_number = fields.Char(index=True)
    quality_status = fields.Selection(
        [("quarantine", "Quarantine"), ("sampling", "Under Sampling"),
         ("released", "Released"), ("rejected", "Rejected"),
         ("recalled", "Recalled")], default="quarantine", required=True, index=True,
    )
    release_date = fields.Date()
    released_by_id = fields.Many2one("res.users", string="Released By", readonly=True)
    coa_number = fields.Char(string="Certificate of Analysis Number")
    laboratory_reference = fields.Char()
    import_shipment_id = fields.Many2one("medical.import.shipment", ondelete="set null")
    storage_location_note = fields.Char()
    quality_notes = fields.Text()

    def action_release(self):
        self.write({"quality_status": "released", "release_date": fields.Date.context_today(self),
                    "released_by_id": self.env.user.id})

    def action_reject(self):
        self.write({"quality_status": "rejected"})
