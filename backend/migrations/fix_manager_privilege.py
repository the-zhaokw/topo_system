"""修复历史数据：部门经理被误设为系统管理员的提权问题。

执行方式：cd backend && python migrations/fix_manager_privilege.py
"""
import sys
sys.path.insert(0, '.')

from enhanced_app import db, Position


def fix():
    """将总经理恢复为管理员职位，取消部门经理/部门负责人的全域管理员资格。"""
    try:
        general_manager = Position.query.filter_by(name='总经理').first()
        if general_manager:
            general_manager.is_admin = True
            general_manager.is_manager = False
            print('  - 已恢复 总经理 的管理员职位权限')

        for name in ('部门经理', '部门负责人'):
            pos = Position.query.filter_by(name=name).first()
            if pos:
                pos.is_manager = True
                pos.is_admin = False
                print(f'  - 已取消 {name} 的系统管理员权限')

        db.session.commit()
        print('完成：权限数据修复成功')
    except Exception as e:
        db.session.rollback()
        print(f'失败：{e}')
        raise


if __name__ == '__main__':
    fix()
