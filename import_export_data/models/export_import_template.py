# -*- coding: utf-8 -*-
import base64
import math
from io import BytesIO

import xlsxwriter
from openpyxl.utils import get_column_letter

from odoo import models, fields, api, _
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl import Workbook
from openpyxl.styles import Alignment,Font
import string


class ExportImportTemplate(models.Model):
    _name = 'export.import.template'
    _description = 'Import/Export Template'

    name = fields.Char('Template Name')
    model_id = fields.Many2one('ir.model', string='Model')
    model_name = fields.Char(string='Model Name', related='model_id.model')
    line_ids = fields.One2many('export.import.template.line', 'template_id', string='Lines')

    file = fields.Binary(string='Template File')


    def import_button(self,model_name=None):
        res = self.sudo().search([('model_name', '=', model_name)])
        if res:
            return True
        else:
            return False


    def cell_format(self, workbook,ws1,col):
        alignment = Alignment(horizontal='center', vertical='center')
        font = Font(name='Calibri', size=14, bold=True)
        workbook.font = font
        workbook.alignment = alignment
        column = ws1.column_dimensions[get_column_letter(col)]  # 列A
        column.width = 30
    def get_title_col(self, col=1):
        data = []
        for i in range(0, col):
            if i == 0:
                for letter in string.ascii_uppercase:
                    data.append(letter)
            else:
                for letter in string.ascii_uppercase:
                    data.append(data[i] + letter)
        return data

    def download_template_file(self):
        report_name = _(self.name)
        # 创建一个新的工作簿
        wb = Workbook()
        ws1 = wb.active
        ws1.title = "sheet1"
        # 创建一个新的工作表，并设置其标题
        ws2 = wb.create_sheet(title="sheet2")
        data_col = self.get_title_col(col=math.ceil(len(self.line_ids) / 26))
        for i in range(0, len(self.line_ids)):
            sheet1_col = 1
            line_id = self.line_ids[i]
            col = data_col[i] + str(sheet1_col)
            if line_id.title_name:
                ws1[col] = line_id.title_name
            else:
                ws1[col] = line_id.field_id.field_description
            self.cell_format(ws1[col],ws1,i+1)
            ws2_col = data_col[i]
            record_num = 0
            if line_id.ttype == 'many2one':
                if line_id.one_field_id:
                    field_name = line_id.one_field_id.name
                else:
                    field_name = 'display_name'
                record = self.env[line_id.relation].sudo().search([])
                for j in range(0, len(record)):
                    sheet2_col = j + 1
                    if hasattr(record[j], field_name) and getattr(record[j], field_name):
                        ws2[ws2_col + str(sheet2_col)] = getattr(record[j], field_name)
                        record_num += 1
                if record_num > 0:
                    # 添加数据验证到 B2 开始的整个 B 列（注意：Excel 的数据验证不能包含整列，因此这里假设有一个合理的最大行数）
                    max_row = 200  # 假设 B 列最多有 100 行
                    for row in range(2, max_row + 1):  # 从第二行开始，避免标题或其他不需要验证的单元格
                        dv = DataValidation(type="list",
                                            formula1=f'=sheet2!${data_col[i]}$1:${data_col[i]}${record_num}')
                        dv.add(ws1.cell(row=row, column=i + 1))
                        ws1.add_data_validation(dv)
            elif line_id.ttype == 'selection':
                field_name = 'display_name'
                selection_ids = line_id.field_id.selection_ids
                for j in range(0, len(selection_ids)):
                    sheet2_col = j + 1
                    if hasattr(selection_ids[j], field_name) and getattr(selection_ids[j], field_name):
                        ws2[ws2_col + str(sheet2_col)] = getattr(selection_ids[j], field_name)
                        record_num += 1
                if record_num > 0:
                    # 添加数据验证到 B2 开始的整个 B 列（注意：Excel 的数据验证不能包含整列，因此这里假设有一个合理的最大行数）
                    max_row = 200  # 假设 B 列最多有 100 行
                    for row in range(2, max_row + 1):  # 从第二行开始，避免标题或其他不需要验证的单元格
                        dv = DataValidation(type="list",
                                            formula1=f'=sheet2!${data_col[i]}$1:${data_col[i]}${record_num}')
                        dv.add(ws1.cell(row=row, column=i + 1))
                        ws1.add_data_validation(dv)
            elif line_id.ttype == 'boolean':
                field_data = ['T', 'F']
                for j in range(0, len(field_data)):
                    sheet2_col = j + 1
                    ws2[ws2_col + str(sheet2_col)] = field_data[j]
                    record_num += 1
                if record_num > 0:
                    # 添加数据验证到 B2 开始的整个 B 列（注意：Excel 的数据验证不能包含整列，因此这里假设有一个合理的最大行数）
                    max_row = 200  # 假设 B 列最多有 100 行
                    for row in range(2, max_row + 1):  # 从第二行开始，避免标题或其他不需要验证的单元格
                        dv = DataValidation(type="list",
                                            formula1=f'=sheet2!${data_col[i]}$1:${data_col[i]}${record_num}')
                        dv.add(ws1.cell(row=row, column=i + 1))
                        ws1.add_data_validation(dv)
        # wb.save("..template_data/data_validation_example.xlsx")
        output = BytesIO()
        wb.save(output)
        raw = output.getvalue()
        # Odoo 20 Binary fields reject raw bytes; pass base64 str (also valid on 18/19).
        result = base64.b64encode(raw).decode()
        filename = '%s' % (report_name)
        filename += '%2Exls'
        self.write({'file': result})
        url = "web/content/?model=" + self._name + "&id=" + str(
            self[:1].id) + "&field=file&download=true&filename=" + filename
        return {
            'name': 'Generic Excel Report',
            'type': 'ir.actions.act_url',
            'url': url,
            'target': 'new',
        }


class ExportImportTemplateLine(models.Model):
    _name = 'export.import.template.line'
    _description = 'Import/Export Template Line'

    template_id = fields.Many2one('export.import.template', string='Template')
    field_id = fields.Many2one('ir.model.fields', string='Field')
    ttype = fields.Selection(related='field_id.ttype', string='Field Type')
    title_name = fields.Char(string='Column Title')
    relation = fields.Char(related='field_id.relation', string='Related Model')
    one_field_id = fields.Many2one('ir.model.fields', string='Field')
