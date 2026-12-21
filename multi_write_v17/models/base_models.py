# -*- coding: utf-8 -*-
from lxml import etree

from odoo import models, api, _


class Base(models.AbstractModel):
    _inherit = "base"

    @api.model
    def get_views(self, views, options=None):
        result = super().get_views(views, options)
        if self.env.context.get("multi_write"):
            result = self._multi_write_inject_footer(result)
        return result

    def write(self, vals):
        res = super().write(vals)
        if (
            self.env.context.get("multi_write")
            and self.env.context.get("multi_write_model") == self._name
        ):
            others = self.browse(self.env.context.get("multi_write_ids") or []) - self
            if others:
                others.with_context(multi_write=False, multi_write_ids=[]).write(vals)
        return res

    def multi_write(self):
        """Button callback used by the injected dialog footer."""
        return {"type": "ir.actions.act_window_close"}

    def _multi_write_inject_footer(self, result):
        for view_type, view in (result.get("views") or {}).items():
            if view_type != "form":
                continue
            form_node = etree.fromstring(view["arch"])
            # Prefer a visible Confirm object button in a footer.
            footer = form_node.xpath("footer")
            if footer:
                footer_el = footer[0]
                existing = footer_el.xpath(".//button[@name='multi_write']")
                if existing:
                    view["arch"] = etree.tostring(form_node, encoding="unicode")
                    continue
            else:
                footer_el = etree.Element("footer")
                form_node.append(footer_el)
            button_confirm = etree.Element("button")
            button_confirm.set("name", "multi_write")
            button_confirm.set("string", _("Confirm"))
            button_confirm.set("class", "btn-primary")
            button_confirm.set("type", "object")
            button_confirm.set(
                "confirm",
                _("The current changes will apply to all selected records. Continue?"),
            )
            footer_el.insert(0, button_confirm)
            view["arch"] = etree.tostring(form_node, encoding="unicode")
        return result
