# -*- coding: utf-8 -*-
# from odoo import http


# class ImportExportData(http.Controller):
#     @http.route('/import_export_data/import_export_data', auth='public')
#     def index(self, **kw):
#         return "Hello, world"

#     @http.route('/import_export_data/import_export_data/objects', auth='public')
#     def list(self, **kw):
#         return http.request.render('import_export_data.listing', {
#             'root': '/import_export_data/import_export_data',
#             'objects': http.request.env['import_export_data.import_export_data'].search([]),
#         })

#     @http.route('/import_export_data/import_export_data/objects/<model("import_export_data.import_export_data"):obj>', auth='public')
#     def object(self, obj, **kw):
#         return http.request.render('import_export_data.object', {
#             'object': obj
#         })

