# -*- coding: utf-8 -*-

from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install', 'maidoo_access_control')
class TestRoleUsersNoAdmin(TransactionCase):
    """admin 不可加入任何角色。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Authority = cls.env['openerphk.authority']
        cls.role = cls.Authority.create({'name': 'No Admin Role Test'})
        cls.normal = cls.env['res.users'].create({
            'name': 'Normal Role User',
            'login': 'normal_role_user_test',
            'email': 'normal_role_user_test@example.com',
            'groups_id': [(6, 0, [cls.env.ref('base.group_user').id])],
        })
        cls.admin = cls.env.ref('base.user_admin')

    def test_normal_user_can_join_role(self):
        """正向：普通用户可加入角色。"""
        self.role.user_ids = [(6, 0, [self.normal.id])]
        self.assertIn(self.normal, self.role.user_ids)

    def test_admin_cannot_join_role(self):
        """逆向：admin 不能写入角色 user_ids。"""
        with self.assertRaises(UserError):
            self.role.user_ids = [(4, self.admin.id)]
        self.assertNotIn(self.admin, self.role.user_ids)

    def test_admin_mixed_with_normal_rejected(self):
        """逆向：与普通用户一并写入时整单拒绝。"""
        with self.assertRaises(UserError):
            self.role.user_ids = [(6, 0, [self.normal.id, self.admin.id])]
        self.assertFalse(self.role.user_ids)
