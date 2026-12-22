# -*- coding: utf-8 -*-
from . import models
from . import wizard
from . import controllers

from odoo import api, SUPERUSER_ID


def uninstall_hook(cr):
    """清理自动安装的字段（仅在真正卸载时执行，升级时跳过）。

    修复要点：
    1. 升级时模块状态为 'to upgrade' 而非 'to remove'，此时不应删除字段；
    2. 同时清理 x_approval_status / x_approval_state / x_approval_instance_id 三个字段。
    注意：即使 uninstall_hook 漏删，base._approval_ensure_fields() 会在 get_views 时自动重建。
    """
    env = api.Environment(cr, SUPERUSER_ID, {})
    # 区分「升级」和「卸载」：升级时模块状态为 'to upgrade'，卸载时为 'to remove'
    module = env['ir.module.module'].search([('name', '=', 'web_approval')], limit=1)
    if module and module.state != 'to remove':
        return
    env['ir.model.fields'].search([
        ('name', 'in', ['x_approval_status', 'x_approval_state', 'x_approval_instance_id'])
    ]).unlink()
