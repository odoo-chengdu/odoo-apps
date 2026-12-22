# -*- coding: utf-8 -*-

from . import models
from . import wizard

def post_init_hook(env):
    """安装/升级后为已有模型预生成按钮权限目录。"""
    env['openerphk.model.button.cache'].sync_all_models()
