# -*- coding: utf-8 -*-

from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install', 'maidoo_access_control')
class TestModelFieldAuthority(TransactionCase):
    """角色字段权限：未启用走原生；启用以 edit/required/hide 覆盖。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Authority = cls.env['openerphk.authority']
        cls.FieldAuth = cls.env['model.field.authority']
        cls.role = cls.Authority.create({'name': 'Field Auth Test Role'})
        cls.user = cls.env['res.users'].create({
            'name': 'Field Auth User',
            'login': 'field_auth_user_test',
            'email': 'field_auth_user_test@example.com',
            'groups_id': [(6, 0, [cls.env.ref('base.group_user').id])],
        })
        cls.role.user_ids = [(4, cls.user.id)]

    def test_empty_selection_is_native(self):
        """正向：未配置字段时 get_model_access 不限制字段。"""
        access = self.Authority.get_model_access(self.user.id, 'res.partner', None)
        self.assertFalse(access.get('field_restricted'))

    def test_update_and_read_flags(self):
        """正向：保存启用后的多选标志可读回。"""
        perms = {
            'name': {'enabled': True, 'edit': True, 'hide': False, 'required': False},
            'email': {'enabled': True, 'edit': False, 'hide': False, 'required': False},
            'phone': {'enabled': True, 'edit': False, 'hide': True, 'required': False},
            'street': {'enabled': True, 'edit': True, 'hide': False, 'required': True},
        }
        result = self.role.update_model_field_authority('res.partner', perms)
        self.assertTrue(result['configured'])
        self.assertEqual(result['field_perms'], perms)

        access = self.Authority.get_model_access(self.user.id, 'res.partner', None)
        self.assertTrue(access.get('field_restricted'))
        self.assertEqual(access.get('field_perms'), perms)

    def test_hide_and_required_mutex(self):
        """逆向：隐藏与必填同时提交时保留隐藏。"""
        result = self.role.update_model_field_authority('res.partner', {
            'email': {'enabled': True, 'edit': True, 'hide': True, 'required': True},
        })
        self.assertEqual(result['field_perms']['email'], {
            'enabled': True,
            'edit': True,
            'hide': True,
            'required': False,
        })

    def test_disabled_not_stored(self):
        """逆向：未启用字段不落库。"""
        result = self.role.update_model_field_authority('res.partner', {
            'name': {'enabled': False, 'edit': True, 'hide': False, 'required': False},
            'email': {'enabled': True, 'edit': False, 'hide': False, 'required': False},
        })
        self.assertEqual(set(result['field_perms']), {'email'})

    def test_clear_selection_restores_native(self):
        """逆向：清空配置删除记录，恢复原生字段权限。"""
        self.role.update_model_field_authority('res.partner', {
            'name': {'enabled': True, 'edit': False, 'hide': True, 'required': False},
        })
        result = self.role.update_model_field_authority('res.partner', {})
        self.assertFalse(result['configured'])
        access = self.Authority.get_model_access(self.user.id, 'res.partner', None)
        self.assertFalse(access.get('field_restricted'))

    def test_multi_role_merge_most_permissive(self):
        """正向：多角色合并时编辑/必填优先于隐藏。"""
        role2 = self.Authority.create({'name': 'Field Auth Role 2'})
        role2.user_ids = [(4, self.user.id)]
        self.role.update_model_field_authority('res.partner', {
            'name': {'enabled': True, 'edit': False, 'hide': True, 'required': False},
            'email': {'enabled': True, 'edit': False, 'hide': False, 'required': False},
        })
        role2.update_model_field_authority('res.partner', {
            'name': {'enabled': True, 'edit': True, 'hide': False, 'required': False},
            'phone': {'enabled': True, 'edit': False, 'hide': True, 'required': False},
        })
        access = self.Authority.get_model_access(self.user.id, 'res.partner', None)
        self.assertEqual(access.get('field_perms'), {
            'name': {'enabled': True, 'edit': True, 'hide': False, 'required': False},
            'email': {'enabled': True, 'edit': False, 'hide': False, 'required': False},
            'phone': {'enabled': True, 'edit': False, 'hide': True, 'required': False},
        })

    def test_legacy_list_and_string_format(self):
        """兼容：旧版列表/字符串格式可规范化。"""
        result = self.role.update_model_field_authority('res.partner', ['name'])
        self.assertEqual(result['field_perms']['name']['edit'], True)
        result2 = self.role.update_model_field_authority('res.partner', {'email': 'hide'})
        self.assertEqual(result2['field_perms']['email']['hide'], True)

    def test_only_configured_fields_are_returned(self):
        """正向：只启用一个字段时，field_perms 仅含该字段。"""
        self.role.update_model_field_authority('res.partner', {
            'email': {'enabled': True, 'edit': False, 'hide': True, 'required': False},
        })
        access = self.Authority.get_model_access(self.user.id, 'res.partner', None)
        self.assertEqual(set(access.get('field_perms') or {}), {'email'})

    def test_get_fields_for_model(self):
        """正向：字段列表包含业务字段且不含 id。"""
        fields = self.role.get_fields_for_field_permission('res.partner')
        names = {f['name'] for f in fields}
        self.assertIn('name', names)
        self.assertNotIn('id', names)

    def test_permission_panel_hides_ir_and_mail_models(self):
        """正向：字段/记录权限模型列表不含 ir.*、mail.*。"""
        models = self.Authority.get_models_for_field_permission()
        tech = {m['model'] for m in models}
        self.assertTrue(any(not n.startswith(('ir.', 'mail.')) for n in tech))
        self.assertFalse(any(n.startswith('ir.') for n in tech))
        self.assertFalse(any(n.startswith('mail.') for n in tech))
        # 搜索系统模型名也不应返回
        searched = self.Authority.get_models_for_field_permission('ir.model')
        self.assertFalse(any(m['model'].startswith('ir.') for m in searched))
