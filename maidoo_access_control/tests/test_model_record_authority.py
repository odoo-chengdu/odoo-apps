# -*- coding: utf-8 -*-

from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install', 'maidoo_access_control')
class TestModelRecordAuthority(TransactionCase):
    """角色记录权限：未启用走原生，启用后按 domain 过滤。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Authority = cls.env['openerphk.authority']
        cls.RecordAuth = cls.env['model.record.authority']
        cls.Partner = cls.env['res.partner']
        cls.role = cls.Authority.create({'name': 'Record Auth Test Role'})
        cls.user = cls.env['res.users'].create({
            'name': 'Record Auth User',
            'login': 'record_auth_user_test',
            'email': 'record_auth_user_test@example.com',
            'groups_id': [(6, 0, [cls.env.ref('base.group_user').id])],
        })
        cls.role.user_ids = [(4, cls.user.id)]
        cls.p_ok = cls.Partner.create({'name': 'RecAuth Visible', 'ref': 'OPHK_OK'})
        cls.p_hide = cls.Partner.create({'name': 'RecAuth Hidden', 'ref': 'OPHK_HIDE'})

    def test_native_when_unconfigured(self):
        """正向：未配置时 get_user_record_domain 返回 None。"""
        domain = self.Authority.get_user_record_domain(self.user.id, 'res.partner')
        self.assertIsNone(domain)

    def test_save_and_filter(self):
        """正向：启用并配置 domain 后用户只能搜到匹配记录。"""
        self.role.update_model_record_authority(
            'res.partner',
            domain="[('ref', '=', 'OPHK_OK')]",
            enabled=True,
        )
        Partner = self.Partner.with_user(self.user)
        found = Partner.search([('id', 'in', [self.p_ok.id, self.p_hide.id])])
        self.assertEqual(found, self.p_ok)

    def test_disabled_keeps_domain_but_native(self):
        """逆向：关闭启用后保留域名，但不生效。"""
        self.role.update_model_record_authority(
            'res.partner',
            domain="[('ref', '=', 'OPHK_OK')]",
            enabled=True,
        )
        self.role.update_model_record_authority(
            'res.partner',
            domain="[('ref', '=', 'OPHK_OK')]",
            enabled=False,
        )
        stored = self.role.get_model_record_authority('res.partner')
        self.assertTrue(stored['configured'])
        self.assertFalse(stored['enabled'])
        self.assertIn('OPHK_OK', stored['domain'])
        self.assertIsNone(self.Authority.get_user_record_domain(self.user.id, 'res.partner'))
        Partner = self.Partner.with_user(self.user)
        found = Partner.search([('id', 'in', [self.p_ok.id, self.p_hide.id])])
        self.assertEqual(set(found.ids), {self.p_ok.id, self.p_hide.id})

    def test_clear_restores_native(self):
        """逆向：清除配置后删除记录，恢复原生。"""
        self.role.update_model_record_authority(
            'res.partner',
            domain="[('ref', '=', 'OPHK_OK')]",
            enabled=True,
        )
        self.role.update_model_record_authority('res.partner', configured=False)
        self.assertIsNone(self.Authority.get_user_record_domain(self.user.id, 'res.partner'))
        self.assertFalse(self.RecordAuth.search([
            ('authority_id', '=', self.role.id),
            ('model_name', '=', 'res.partner'),
        ]))

    def test_multi_role_or(self):
        """正向：多角色启用 domain 取并集。"""
        role2 = self.Authority.create({'name': 'Record Auth Role 2'})
        role2.user_ids = [(4, self.user.id)]
        self.role.update_model_record_authority(
            'res.partner', domain="[('ref', '=', 'OPHK_OK')]", enabled=True,
        )
        role2.update_model_record_authority(
            'res.partner', domain="[('ref', '=', 'OPHK_HIDE')]", enabled=True,
        )
        Partner = self.Partner.with_user(self.user)
        found = Partner.search([('id', 'in', [self.p_ok.id, self.p_hide.id])])
        self.assertEqual(set(found.ids), {self.p_ok.id, self.p_hide.id})

    def test_access_check_blocks_forbidden(self):
        """逆向：直接访问域外记录触发 AccessError。"""
        self.role.update_model_record_authority(
            'res.partner',
            domain="[('ref', '=', 'OPHK_OK')]",
            enabled=True,
        )
        with self.assertRaises(AccessError):
            self.p_hide.with_user(self.user).check_access('read')
