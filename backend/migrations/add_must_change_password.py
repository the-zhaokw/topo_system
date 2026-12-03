"""为 users 表添加 must_change_password 列，用于密码重置后强制修改密码"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from enhanced_app import app, db, init_extensions
from sqlalchemy import text


def migrate():
    """为 users 表添加 must_change_password 列"""
    init_extensions(app)

    with app.app_context():
        try:
            print("开始迁移：添加 must_change_password 列...")

            result = db.session.execute(text("PRAGMA table_info(users)"))
            columns = [row[1] for row in result]

            if 'must_change_password' not in columns:
                db.session.execute(
                    text("ALTER TABLE users ADD COLUMN must_change_password BOOLEAN DEFAULT 0")
                )
                db.session.commit()
                print("  - 成功为 users 表添加 must_change_password 列")
            else:
                print("  - must_change_password 列已存在，跳过")

            print("\n迁移完成！")
        except Exception as e:
            db.session.rollback()
            print(f"\n迁移失败: {e}")
            import traceback
            traceback.print_exc()
            raise


if __name__ == '__main__':
    migrate()
