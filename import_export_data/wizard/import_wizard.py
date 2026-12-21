# -*- coding: utf-8 -*-
import base64
from io import BytesIO

from odoo import models, fields, _
from odoo.exceptions import ValidationError

try:
    from openpyxl import load_workbook
except ImportError:  # pragma: no cover
    load_workbook = None


class ImportExportWizard(models.TransientModel):
    _name = "import.export.wizard"
    _description = "Import / Export Wizard"

    template_id = fields.Many2one("export.import.template", string="Import Template")
    model_name = fields.Char(string="Model")
    import_file = fields.Binary(string="Import File")
    error = fields.Char(string="Import Error")

    def export_template(self):
        return self.template_id.download_template_file()

    def _get_import_bytes(self):
        data = self.import_file
        if not data:
            raise ValidationError(_("Please upload an Excel file."))
        # Odoo 20 Binary fields return BinaryValue; 18/19 may return base64 str/bytes.
        if hasattr(data, "content"):
            return bytes(data.content)
        if isinstance(data, str):
            return base64.b64decode(data)
        if isinstance(data, (bytes, bytearray)):
            try:
                return base64.b64decode(data, validate=True)
            except Exception:
                return bytes(data)
        if hasattr(data, "to_base64"):
            return base64.b64decode(data.to_base64())
        return base64.b64decode(bytes(data))

    def get_sheet_data(self, raw_bytes):
        if load_workbook is None:
            raise ValidationError(_("Python package openpyxl is required to import Excel files."))
        wb = load_workbook(filename=BytesIO(raw_bytes), read_only=True, data_only=True)
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return []
        headers = [str(h).strip() if h is not None else "" for h in rows[0]]
        data_map = []
        for row in rows[1:]:
            if row is None or all(c is None or str(c).strip() == "" for c in row):
                continue
            data = {}
            for idx, header in enumerate(headers):
                if not header:
                    continue
                data[header] = row[idx] if idx < len(row) else None
            data_map.append(data)
        return data_map

    def format_data(self, data):
        new_data = []
        line_ids = self.template_id.line_ids
        for data_one in data:
            val = {}
            company_id = None
            company_name = data_one.get("公司") or data_one.get("Company")
            if company_name:
                company_id = self.env["res.company"].sudo().search([("name", "=", company_name)], limit=1)
                if company_id:
                    val["company_id"] = company_id.id
            for line_id in line_ids:
                field_name = line_id.title_name or line_id.field_id.field_description
                data_value = data_one.get(field_name)
                if data_value not in (None, False, ""):
                    if line_id.ttype == "many2one":
                        one_field_name = line_id.one_field_id.name if line_id.one_field_id else "display_name"
                        Relation = self.env[line_id.relation].sudo()
                        domain = [(one_field_name, "=", data_value)]
                        if "company_id" in Relation._fields and company_id:
                            domain = [
                                (one_field_name, "=", data_value),
                                "|",
                                ("company_id", "=", company_id.id),
                                ("company_id", "=", False),
                            ]
                        res = Relation.search(domain, limit=1)
                        val[line_id.field_id.name] = res.id if res else False
                    elif line_id.ttype == "boolean":
                        text = str(data_value).strip().upper()
                        val[line_id.field_id.name] = text in ("T", "TRUE", "1", "Y", "YES", "是")
                    elif line_id.ttype == "selection":
                        mark = False
                        for selection_id in line_id.field_id.selection_ids:
                            if selection_id.display_name == str(data_value):
                                val[line_id.field_id.name] = selection_id.value
                                mark = True
                                break
                        if not mark:
                            val[line_id.field_id.name] = False
                    else:
                        val[line_id.field_id.name] = data_value
                else:
                    val[line_id.field_id.name] = False
            new_data.append(val)
        return new_data

    def import_data(self):
        self.ensure_one()
        if not self.template_id:
            raise ValidationError(_("Please select an import template."))
        model = self.env[self.template_id.model_name].sudo()
        try:
            sheet_data = self.get_sheet_data(self._get_import_bytes())
            new_data = self.format_data(sheet_data)
            if not new_data:
                raise ValidationError(_("No data rows found in the file."))
            model.create(new_data)
        except ValidationError:
            raise
        except Exception as e:
            self.error = str(e)
            raise ValidationError(str(e)) from e
        return {
            "type": "ir.actions.client",
            "tag": "reload",
        }
