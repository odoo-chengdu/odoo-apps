# maidoo_access_control

基于 Odoo 19 的角色权限配置模块，在标准 `res.groups` / ACL 之外，提供**菜单可见性**、**模型 CRUD**、**按钮**、**字段** 等多层细粒度权限控制。

| 属性 | 值 |
|------|-----|
| 模块名 | `maidoo_access_control` |
| 版本 | 19.0.1.0.0 |
| 依赖 | `base`, `web`, `hr` |
| Python 依赖 | `xlrd` |
| 许可证 | LGPL-3 |
| 应用 | 是（System settings 下权限菜单） |

---

## 功能概览

- 角色（Role）管理：支持父子层级、关联部门
- 可视化菜单权限配置（zTree 树形勾选）
- 按模型统一配置增删改查、导出权限
- 按钮级白名单：视图内按钮 + 绑定窗口动作/服务器动作/报表
- 字段级权限：隐藏 / 强制只读 / 强制可编辑
- 运行时自动裁剪侧边栏菜单
- 运行时控制列表/表单 create、edit、delete、export
- 控制「操作」菜单内建项（导出、复制、删除、归档）
- Excel 批量导入角色的生效用户或群组
- 可选 App 端页面与菜单权限

---

## 与 Odoo 原生权限的关系

| 层级 | Odoo 原生 | maidoo_access_control |
|------|-----------|---------------------|
| 模型 ACL | `ir.model.access` | 不替代，与之叠加 |
| 记录规则 | `ir.rule` | 不替代，与之叠加 |
| 菜单可见 | `groups` 属性 | **角色菜单勾选**进一步裁剪 |
| 视图按钮 | `groups` 属性 | **按钮白名单**进一步控制 |
| 字段 | `groups` / `readonly` | **按角色+菜单**动态覆盖 |

> 用户未分配任何角色时，完全走 Odoo 原生菜单与权限，不受本模块限制。

---

## 菜单结构

路径：**System settings**

| 菜单 | 说明 |
|------|------|
| Role Menu Permissions | 角色菜单权限配置（主入口，Client Action） |
| App pages | 维护 App 端可授权页面名称 |

---

## 核心数据模型

| 模型 | 技术名 | 说明 |
|------|--------|------|
| 权限角色 | `openerphk.authority` | 角色主表，关联菜单、用户、部门 |
| 模型级权限 | `model.menu.authority` | 按角色+模型：增删改查、导出、按钮白名单 |
| 菜单级权限（旧） | `sub.menu.authority` | 历史菜单粒度权限，新建时自动迁移到模型级 |
| 字段权限 | `openerphk.field.menu.authority` | 按角色+菜单+字段：可见性、编辑模式 |
| App 页面 | `openerphk.app.page` | 可授权的 App 页面名称 |
| App 菜单 | `app.menu` | 移动端菜单树 |
| App 菜单权限 | `app.menu.authority` | App 菜单 CRUD 权限 |

### 角色字段（`openerphk.authority`）

| 字段 | 说明 |
|------|------|
| `name` | 角色名称 |
| `parent_id` / `child_ids` | 父子角色层级 |
| `department_id` / `company_id` | 所属部门与公司 |
| `menu_ids` | 授权的 Web 后台菜单 |
| `user_ids` | 生效用户 |
| `app_page_ids` | 授权的 App 页面 |
| `app_menu_ids` | 授权的 App 菜单 |

---

## 配置步骤

### 1. 创建角色

方式一：**System settings → Role Menu Permissions** 侧栏快速新建

方式二：通过角色 Form（弹窗）创建，设置名称、上级角色、部门

约束：

- 子角色的部门必须与上级角色一致
- 设置上级角色时，部门会自动继承

### 2. 配置菜单权限

1. 在 **Role Menu Permissions** 中选择公司 / 部门 / 角色
2. 右侧 zTree 勾选该角色可见的后台菜单
3. 勾选上级菜单时，其全部下级菜单会自动对用户可见
4. 点击叶子菜单节点，打开子权限面板

### 3. 配置子权限（菜单节点面板）

针对每个已勾选菜单，可配置：

#### 基础 CRUD

| 权限 | 控制范围 |
|------|----------|
| edit（写） | 表单编辑、归档 |
| create（建） | 新建记录、复制 |
| delete（删） | 删除记录 |
| export（导出） | 列表导出 Excel |

> 已勾选菜单但尚未打开过子权限面板时，默认四项全开。

#### 按钮白名单

- 自动扫描菜单对应模型的 list/form/kanban 视图中的 `<button>`
- 同时采集模型绑定的窗口动作、服务器动作、报表（Action 菜单 / Print）
- **仅勾选的按钮/动作对用户可见**，未配置白名单时不限制

按钮 Key 格式：

```
object:action_confirm          # 视图按钮
binding:ir.actions.act_window:42  # 绑定窗口动作
binding:ir.actions.server:15      # 绑定服务器动作
binding:ir.actions.report:8       # 绑定报表
```

#### 字段权限

对每个字段可设置：

| 模式 | 效果 |
|------|------|
| Default | 遵循视图原生定义 |
| Force readonly | 强制只读 |
| Force editable | 强制可编辑 |
| Invisible | 隐藏字段（列表列也隐藏） |

规则按「角色 + 菜单 + 字段」存储，多角色取并集。

### 4. 分配用户

方式一：角色 Form 中维护 `user_ids`

方式二：用户 Form 中维护 `authority_ids`

方式三：Excel 批量导入

- 下载模板：按用户（名称+登录）或按群组（群组名称）
- 通过导入向导批量关联到角色

---

## 运行时行为

### 菜单裁剪

前端 `menu_service_ext.js` 在用户登录加载菜单时：

1. 调用 `openerphk.authority.get_users_menu()`
2. 若用户有角色，隐藏未授权菜单及其空父级
3. 若用户无角色，返回 `use_native: true`，走 Odoo 原生菜单

### 视图权限

继承 `ir.ui.view._postprocess_access_rights`：

- 根据角色合并 `model.menu.authority` 设置 list/form 的 `create`、`edit`、`delete`、`export_xlsx`
- 按按钮白名单设置 `<button invisible="1">`
- 按字段规则设置字段 `invisible` / `readonly`

继承 `base.get_view`：传递 `openerphk_action_id`，供字段规则匹配当前菜单入口。

### 操作菜单

`action_menu_static_patch.js` 控制 List/Form 控制器内建操作：

- 导出 → `openerphk_export`
- 复制 → `openerphk_create`
- 删除 → `openerphk_delete`
- 归档/取消归档 → `openerphk_write`

### Toolbar 绑定动作

继承 `ir.actions.actions.get_bindings`：

- 过滤模型绑定的窗口动作、服务器动作、报表
- 与按钮白名单中 `binding:*` Key 保持一致

---

## 用户管理扩展

`res.users` 扩展字段：

| 字段 | 说明 |
|------|------|
| `authority_ids` | 用户关联的角色（多选） |
| `authority_id` | 角色（单选，用于筛选面板） |
| `usr_name` / `sex` / `work_phone` 等 | 用户扩展信息 |
| `user_state` | 正常 / 禁用 |

提供 **分配角色** 快捷动作，打开专用 Form 视图。

---

## 前端资源

| 路径 | 说明 |
|------|------|
| `static/src/authority_role_menu/` | 角色菜单权限 Client Action |
| `static/src/authority_menu/` | 菜单权限配置面板（zTree + CRUD/按钮/字段） |
| `static/src/authority/menu_service_ext.js` | 菜单服务扩展，运行时裁剪 |
| `static/src/authority/action_menu_static_patch.js` | 操作菜单静态项控制 |
| `static/src/authority/view_service_toolbar_patch.js` | Toolbar 过滤 |
| `static/src/ztree_many2many/` | zTree Many2many 组件 |
| `static/lib/ztree_lib/` | zTree 库（依赖 jQuery） |

---

## 典型使用场景

### 场景 1：销售只看销售菜单

1. 创建角色「Sales User」
2. 勾选 Sales 相关菜单
3. 对 `sale.order` 关闭 delete、export
4. 将销售团队成员加入 `user_ids`

### 场景 2：同一模型不同入口不同字段权限

销售订单可能从「Sales → Orders」和「DRSS」两个菜单进入：

- 分别为两个菜单配置不同的字段可见/只读规则
- 运行时按 `action_id` 匹配对应菜单的规则

### 场景 3：只允许点击「确认」按钮

1. 打开菜单子权限面板 → 按钮权限
2. 仅勾选 `object:action_confirm`
3. 其他视图按钮与绑定动作对用户不可见

---

## 安装要求

```bash
pip install xlrd
```

安装模块后，为需要受控的用户分配角色即可生效；未分配角色的用户不受影响。

---

## 目录结构

```
maidoo_access_control/
├── __manifest__.py
├── models/
│   ├── openerphk_authority.py   # 角色、权限逻辑、视图后处理
│   ├── openerphk_app_page.py    # App 页面
│   └── res_users.py             # 用户扩展
├── wizard/
│   └── import_authority_wizard.py  # Excel 导入用户/群组
├── views/
│   ├── menu.xml
│   ├── openerphk_authority.xml
│   ├── authority_role_menu_client.xml
│   ├── openerphk_app_page.xml
│   └── res_users.xml
├── security/
│   └── ir.model.access.csv
├── static/
│   ├── src/                     # OWL 组件与 patches
│   ├── lib/ztree_lib/           # zTree
│   └── template/                # Excel 导入模板
├── tools/
│   └── tools.py
└── i18n/
    └── zh_CN.po
```

---

## 注意事项

1. **与原生 groups 叠加**：角色菜单裁剪发生在 groups 过滤之后，两者同时生效
2. **多角色并集**：用户拥有多个角色时，菜单取并集，CRUD/按钮/字段权限取 OR 合并
3. **上级菜单继承**：仅勾选父菜单时，所有子菜单自动对用户可见
4. **卸载影响**：卸载模块不会自动清理已分配角色数据，建议卸载前备份
5. **jQuery 依赖**：zTree 需要 jQuery，manifest 中已通过 `web._assets_jquery` 引入

---

## 与 web_approval 的区别

| 模块 | 定位 |
|------|------|
| `maidoo_access_control` | 角色驱动的菜单/按钮/字段权限控制 |
| `web_approval` | 单据审批流程引擎（提交、审批、驳回） |

两者可并存：权限模块控制「谁能看到什么、能点什么」，审批模块控制「单据何时需要审批流转」。
