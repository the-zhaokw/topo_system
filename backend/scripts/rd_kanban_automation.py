#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
研发看板自动化任务
==================

供 cron / Windows 任务计划程序定时调用：
  - 周报自动汇总：把本周 weekly_report 列汇总成一张 Markdown 周报卡片并通知项目成员
  - 客户问题 SLA 扫描：发现逾期未解决的问题并通知负责人/项目经理（24 小时内去重）

示例：
    python backend/scripts/rd_kanban_automation.py --weekly --sla
    python backend/scripts/rd_kanban_automation.py --sla --project-id 3
    python backend/scripts/rd_kanban_automation.py --weekly --no-notify

建议频率：周报每周一 09:00，SLA 扫描每小时或每天一次。
"""
import argparse
import os
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)


def main():
    parser = argparse.ArgumentParser(description='研发看板自动化任务')
    parser.add_argument('--weekly', action='store_true', help='生成/更新周报卡片')
    parser.add_argument('--sla', action='store_true', help='扫描客户问题 SLA 逾期')
    parser.add_argument('--project-id', type=int, default=None,
                        help='只处理指定项目；不传则处理所有进行中项目')
    parser.add_argument('--days', type=int, default=7, help='周报统计天数，默认 7')
    parser.add_argument('--no-notify', action='store_true', help='只生成数据，不发通知')
    args = parser.parse_args()

    if not args.weekly and not args.sla:
        parser.error('至少指定 --weekly 或 --sla')

    from enhanced_app import app, db, init_extensions, Project
    from api.rd_kanban import publish_weekly_summary, scan_overdue_issues

    init_extensions(app)

    with app.app_context():
        # 首次在空库执行时建表；已有库为幂等操作
        db.create_all()
        query = Project.query
        if args.project_id:
            query = query.filter(Project.id == args.project_id)
        else:
            query = query.filter(Project.status.notin_(['completed', 'cancelled']))
        projects = query.order_by(Project.id).all()

        if not projects:
            print('没有需要处理的项目')
            return 0

        print(f'处理项目数: {len(projects)}')
        failures = 0
        for project in projects:
            print(f'\n[{project.id}] {project.name}')
            if args.weekly:
                result = publish_weekly_summary(
                    project.id,
                    created_by=project.owner_id or project.manager_id,
                    days=args.days,
                    notify=not args.no_notify,
                )
                if result.get('error'):
                    failures += 1
                    print(f'  周报失败: {result["error"]}')
                else:
                    print(f"  周报: {result['title']} | 条目 {result['count']} | "
                          f"通知 {result['notified']}")
            if args.sla:
                result = scan_overdue_issues(
                    project.id, notify=not args.no_notify)
                if result.get('error'):
                    failures += 1
                    print(f'  SLA 失败: {result["error"]}')
                else:
                    print(f"  SLA: 逾期 {result['overdue_count']} | "
                          f"新建通知 {result['notification_created']} | "
                          f"去重跳过 {result['notification_skipped']}")

        return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
