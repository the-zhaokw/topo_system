"""
物料管理系统API接口
包含物料分类、物料主数据、仓库库位、库存管理、序列号管理等功能
"""

from flask import Blueprint, request, jsonify, current_app
from flask_restful import Api, Resource
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy import or_, func
from datetime import datetime, timezone, timedelta
from utils.time_utils import to_utc_iso, naive_now, now_china
from utils.api_response import clamp_pagination

# 统一权限系统
from utils.permission_unified import (
    require_perm as _require_perm,
    require_any as _require_any,
    require_admin as _require_admin,
    check_perm as _check_perm,
    check_module as _check_module,
    filter_query_by_perm as _filter_query_by_perm,
    is_system_admin as _is_system_admin,
)

# 延迟导入数据库和模型以避免循环导入
from enhanced_app import (
    db, MaterialCategory, Material, Warehouse, Location,
    Inventory, SerialNumber, InventoryTransaction, MaterialRelationship,
)

def get_db():
    """延迟获取数据库实例，避免循环导入"""
    from enhanced_app import get_db_instance
    return get_db_instance()

def get_app():
    from enhanced_app import app
    return app

def get_models():
    from enhanced_app import MaterialCategory, Material, Warehouse, Location, Inventory, SerialNumber, InventoryTransaction, MaterialRelationship
    return MaterialCategory, Material, Warehouse, Location, Inventory, SerialNumber, InventoryTransaction, MaterialRelationship

# 创建物料管理蓝图
materials_bp = Blueprint('materials', __name__, url_prefix='/materials')

# ---------------------------------------------------------------------------
# 权限守卫（2026-12-11）
# 物料端点多为 Resource 类，同一端点按 HTTP 方法区分动作。
# 之前文件虽 import 了权限工具但从未调用（28 个端点仅 JWT），这里统一按方法补码。
# ---------------------------------------------------------------------------
_MATERIALS_SPECIAL_CODES = {
    'export_materials': 'material:export',
    'import_materials': 'material:import',
    'get_inventory_value': 'material:view_reports',
    'get_material_turnover': 'material:view_reports',
    'get_top_materials': 'material:view_reports',
    'materialalertreportresource': 'material:view_reports',
    'materialflowreportresource': 'material:view_reports',
    'materialreportresource': 'material:view_reports',
    'inventorystatsresource': 'material:inventory_view',
    'inventoryalertresource': 'material:inventory_view',
}
_MATERIALS_METHOD_CODES = {
    'GET': 'material:view',
    'POST': 'material:create',
    'PUT': 'material:edit',
    'DELETE': 'material:delete',
}


@materials_bp.before_request
def _guard_materials():
    from flask_jwt_extended import verify_jwt_in_request, get_jwt_identity
    from utils.permission_unified import check_perm

    if request.method == 'OPTIONS':
        return None
    try:
        verify_jwt_in_request()
    except Exception:
        return jsonify({'error': '未登录或登录已过期'}), 401

    endpoint = request.endpoint.rsplit('.', 1)[-1] if request.endpoint else ''
    if endpoint in _MATERIALS_SPECIAL_CODES:
        code = _MATERIALS_SPECIAL_CODES[endpoint]
    elif endpoint in ('inventoryresource', 'inventorytransactionresource', 'inventorycheckresource'):
        # 库存/出入库：读用 inventory_view，写用 inventory_edit
        code = ('material:inventory_view' if request.method == 'GET'
                else 'material:inventory_edit')
    elif endpoint == 'warehouseresource':
        code = 'material:warehouse_manage'
    elif endpoint == 'serialnumberresource':
        code = 'material:serial_manage'
    elif endpoint == 'materialcategoryresource':
        code = 'material:category_manage'
    else:
        code = _MATERIALS_METHOD_CODES.get(request.method)
    if not code:
        return None

    from enhanced_app import User
    user = User.query.get(get_jwt_identity())
    if not user:
        return jsonify({'error': '用户不存在'}), 401
    if not check_perm(user, code):
        return jsonify({
            'error': f'缺少权限：{code}',
            'code': 'PERMISSION_DENIED',
            'required_permission': code,
        }), 403
    from services.warehouse_scope import enforce_warehouse_scope
    return enforce_warehouse_scope()
materials_api = Api(materials_bp)


def _check_perm_or_admin(user, perm_code):
    """内部权限校验：管理员/超管直接放行，否则校验细分权限。"""
    if not user:
        return False
    return _check_perm(user, perm_code)


def require_material_perm(perm_code):
    """物料子路由权限校验装饰器。"""
    from functools import wraps
    def decorator(f):
        @wraps(f)
        @jwt_required()
        def wrapper(*args, **kwargs):
            current_user_id = get_jwt_identity()
            try:
                current_user_id = int(current_user_id)
            except (TypeError, ValueError):
                pass
            from enhanced_app import User
            user = User.query.get(current_user_id)
            if not user:
                return {'error': '用户不存在'}, 404
            if not _check_perm_or_admin(user, perm_code):
                return {'error': '权限不足', 'code': 'PERMISSION_DENIED', 'required_permission': perm_code}, 403
            return f(*args, **kwargs)
        return wrapper
    return decorator

class MaterialCategoryResource(Resource):
    """物料分类管理API"""

    method_decorators = {
        'get': [require_material_perm('material:view')],
        'post': [require_material_perm('material:category_manage')],
        'put': [require_material_perm('material:category_manage')],
        'delete': [require_material_perm('material:category_manage')],
    }

    def get(self, category_id=None):
        """获取物料分类列表或单个分类详情"""
        db = get_db()
        app = get_app()
        MaterialCategory, Material, _, _, _, _, _, _ = get_models()
        
        if category_id:
            category = db.session.get(MaterialCategory, category_id)
            if not category:
                return {'error': '物料分类不存在'}, 404
                
            # 获取子分类
            children = db.session.query(MaterialCategory).filter_by(parent_id=category_id).all()
                
            return {
                'id': category.id,
                'name': category.name,
                'code': category.code,
                'description': category.description,
                'parent_id': category.parent_id,
                'level': category.level,
                'children': [{
                    'id': child.id,
                    'name': child.name,
                    'code': child.code,
                    'description': child.description,
                    'parent_id': child.parent_id,
                    'level': child.level,
                    'created_at': to_utc_iso(child.created_at) if child.created_at else None
                } for child in children],
                'created_at': to_utc_iso(category.created_at) if category.created_at else None
            }
            
        # 获取查询参数
        parent_id = request.args.get('parent_id')
            
        # 构建查询
        query = db.session.query(MaterialCategory)
            
        if parent_id:
            query = query.filter_by(parent_id=parent_id)
        else:
            # 默认获取顶级分类
            query = query.filter_by(parent_id=None)
            
        categories = query.all()
        category_ids = [cat.id for cat in categories]

        # 一次性聚合子分类和物料数量，避免逐分类 COUNT（N+1）
        child_counts = dict(
            db.session.query(MaterialCategory.parent_id, func.count(MaterialCategory.id))
            .filter(MaterialCategory.parent_id.in_(category_ids))
            .group_by(MaterialCategory.parent_id)
            .all()
        ) if category_ids else {}
        material_counts = dict(
            db.session.query(Material.category_id, func.count(Material.id))
            .filter(Material.category_id.in_(category_ids))
            .group_by(Material.category_id)
            .all()
        ) if category_ids else {}

        result = []
        for cat in categories:
            child_count = child_counts.get(cat.id, 0)
            material_count = material_counts.get(cat.id, 0)
                
            result.append({
                'id': cat.id,
                'name': cat.name,
                'code': cat.code,
                'description': cat.description,
                'parent_id': cat.parent_id,
                'level': cat.level,
                'child_count': child_count,
                'material_count': material_count,
                'has_children': child_count > 0,
                'created_at': to_utc_iso(cat.created_at) if cat.created_at else None
            })
            
        return result
    
    def post(self, category_id=None):
        """创建物料分类"""
        db = get_db()
        app = get_app()
        MaterialCategory, _, _, _, _, _, _, _ = get_models()
        
        data = request.get_json()
            
        # 验证必填字段
        required_fields = ['name', 'code']
        for field in required_fields:
            if field not in data or not data[field]:
                return {'error': f'字段{field}是必填的'}, 400
            
        # 检查编码是否重复
        if db.session.query(MaterialCategory).filter_by(code=data['code']).first():
            return {'error': '分类编码已存在'}, 400
            
        # 创建分类
        category = MaterialCategory(
            name=data['name'],
            code=data['code'],
            description=data.get('description', ''),
            parent_id=data.get('parent_id'),
            level=data.get('level', 1)
        )
            
        db.session.add(category)
        db.session.commit()
            
        return {
            'id': category.id,
            'name': category.name,
            'code': category.code,
            'description': category.description,
            'parent_id': category.parent_id,
            'level': category.level,
            'message': '物料分类创建成功'
        }, 201
    
    def put(self, category_id):
        """更新物料分类"""
        db = get_db()
        app = get_app()
        MaterialCategory, _, _, _, _, _, _, _ = get_models()
        
        data = request.get_json()
            
        category = db.session.get(MaterialCategory, category_id)
        if not category:
            return {'error': '物料分类不存在'}, 404
            
        # 检查编码是否重复（排除当前分类）
        if 'code' in data and data['code'] != category.code:
            if db.session.query(MaterialCategory).filter(MaterialCategory.code == data['code'], MaterialCategory.id != category_id).first():
                return {'error': '分类编码已存在'}, 400
            
        # 更新字段
        if 'name' in data:
            category.name = data['name']
        if 'code' in data:
            category.code = data['code']
        if 'description' in data:
            category.description = data['description']
        if 'parent_id' in data:
            category.parent_id = data['parent_id']
        if 'level' in data:
            category.level = data['level']
            
        db.session.commit()
            
        return {
            'id': category.id,
            'name': category.name,
            'code': category.code,
            'description': category.description,
            'parent_id': category.parent_id,
            'level': category.level,
            'message': '物料分类更新成功'
        }
    
    def delete(self, category_id):
        """删除物料分类"""
        db = get_db()
        app = get_app()
        MaterialCategory, Material, _, _, _, _, _, _ = get_models()
        
        category = db.session.get(MaterialCategory, category_id)
        if not category:
            return {'error': '物料分类不存在'}, 404
            
        # 检查是否有子分类
        sub_categories = db.session.query(MaterialCategory).filter_by(parent_id=category_id).all()
        if sub_categories:
            return {'error': '该分类下存在子分类，无法删除'}, 400
            
        # 检查是否有物料使用该分类
        materials = db.session.query(Material).filter_by(category_id=category_id).all()
        if materials:
            return {'error': '该分类下存在物料，无法删除'}, 400
            
        db.session.delete(category)
        db.session.commit()
            
        return {'message': '物料分类删除成功'}

class MaterialResource(Resource):
    """物料主数据管理API"""

    method_decorators = {
        'get': [require_material_perm('material:view')],
        'post': [require_material_perm('material:create')],
        'put': [require_material_perm('material:edit')],
        'delete': [require_material_perm('material:delete')],
    }

    def get(self, material_id=None):
        """获取物料列表或单个物料详情"""
        db = get_db()
        app = get_app()
        MaterialCategory, Material, _, _, Inventory, SerialNumber, _, _ = get_models()
        from sqlalchemy import or_
        
        if material_id:
            material = db.session.get(Material, material_id)
            if not material:
                return {'error': '物料不存在'}, 404
                
            return self._serialize_material(material, db)
            
        # 获取查询参数
        category_id = request.args.get('category_id')
        keyword = request.args.get('keyword')
            
        # 构建查询
        query = db.session.query(Material)
            
        if category_id:
            query = query.filter_by(category_id=category_id)
            
        if keyword:
            query = query.filter(or_(
                Material.name.ilike(f'%{keyword}%'),
                Material.code.ilike(f'%{keyword}%'),
                Material.spec.ilike(f'%{keyword}%')
            ))
            
        try:
            page = max(int(request.args.get('page', 1)), 1)
            per_page = min(max(int(request.args.get('per_page', 100)), 1), 200)
        except ValueError:
            return {'error': 'page/per_page 必须为数字'}, 400

        materials = query.offset((page - 1) * per_page).limit(per_page).all()
        material_ids = [m.id for m in materials]

        category_ids = list({m.category_id for m in materials if m.category_id})
        category_map = {
            c.id: c for c in db.session.query(MaterialCategory)
            .filter(MaterialCategory.id.in_(category_ids)).all()
        } if category_ids else {}

        inventory_rows = db.session.query(
            Inventory.material_id, func.sum(Inventory.quantity)
        ).filter(Inventory.material_id.in_(material_ids)).group_by(Inventory.material_id).all() if material_ids else []
        inventory_map = {row[0]: row[1] or 0 for row in inventory_rows}

        serial_rows = db.session.query(
            SerialNumber.material_id, func.count(SerialNumber.id)
        ).filter(SerialNumber.material_id.in_(material_ids)).group_by(SerialNumber.material_id).all() if material_ids else []
        serial_map = {row[0]: row[1] for row in serial_rows}

        return [
            self._serialize_material(
                material, db,
                inventory_map=inventory_map,
                serial_map=serial_map,
                category_map=category_map,
                include_locations=False
            )
            for material in materials
        ]
    
    def post(self, material_id=None):
        """创建物料"""
        db = get_db()
        app = get_app()
        MaterialCategory, Material, _, _, _, _, _, _ = get_models()
        
        data = request.get_json()
            
        # 验证必填字段
        required_fields = ['material_code', 'name', 'category_id', 'unit']
        for field in required_fields:
            if field not in data or not data[field]:
                return {'error': f'字段{field}是必填的'}, 400
            
        # 检查物料编码是否重复
        if db.session.query(Material).filter_by(code=data['material_code']).first():
            return {'error': '物料编码已存在'}, 400
            
        # 检查分类是否存在
        category = db.session.get(MaterialCategory, data['category_id'])
        if not category:
            return {'error': '物料分类不存在'}, 400
            
        # 创建物料
        material = Material(
            code=data['material_code'],
            name=data['name'],
            category_id=data['category_id'],
            spec=data.get('specification', ''),
            unit=data['unit'],
            description=data.get('description', ''),
            safety_stock=data.get('safety_stock', 0.0),
            supplier=data.get('supplier', ''),
            supplier_code=data.get('supplier_code', ''),
            unit_cost=data.get('unit_cost', 0.0),
            created_by=data.get('created_by', 1)
        )
        
        db.session.add(material)
        db.session.flush()
        from services.material_support import audit_log, snapshot
        audit_log('create_material', 'material', material.id, after=snapshot(material),
                  details={'code': material.code, 'doc_no': material.code})
        db.session.commit()
        
        return self._serialize_material(material, db), 201
    
    def put(self, material_id):
        """更新物料"""
        db = get_db()
        app = get_app()
        MaterialCategory, Material, _, _, _, _, _, _ = get_models()
        
        material = db.session.get(Material, material_id)
        if not material:
            return {'error': '物料不存在'}, 404
            
        data = request.get_json()
        from services.material_support import audit_log, snapshot

        # R-MAT-04：已产生库存交易后禁止修改编码/单位/追溯策略/分类，技术变更走 ECN
        has_tx = db.session.query(InventoryTransaction.id).filter_by(
            material_id=material_id).first() is not None
        locked_fields = {'material_code', 'unit', 'category_id', 'trace_mode'}
        if has_tx and any(k in data and data[k] != getattr(
                material, 'code' if k == 'material_code' else k, None)
                for k in locked_fields):
            return {'error': '物料已产生库存交易，禁止修改编码/单位/分类/追溯策略，请走 ECN 版本变更',
                    'code': 'MASTER_DATA_CONFLICT'}, 409
        # R-MAT-01：物料生效必须走审批，禁止直接改为 active
        if data.get('status') == 'active' and material.status != 'active':
            return {'error': '物料生效须通过 /materials/{id}/approve 审批流程',
                    'code': 'DOC_STATE_INVALID'}, 409
        before = snapshot(material)

        # 更新字段
        if 'material_code' in data:
            # 检查物料编码是否重复（排除当前物料）
            if db.session.query(Material).filter(
                Material.code == data['material_code'],
                Material.id != material_id
            ).first():
                return {'error': '物料编码已存在'}, 400
            material.code = data['material_code']
            
        if 'name' in data:
            material.name = data['name']
        if 'category_id' in data:
            # 检查分类是否存在
            category = db.session.get(MaterialCategory, data['category_id'])
            if not category:
                return {'error': '物料分类不存在'}, 400
            material.category_id = data['category_id']
        if 'specification' in data:
            material.spec = data['specification']
        if 'unit' in data:
            material.unit = data['unit']
        if 'description' in data:
            material.description = data['description']
        if 'safety_stock' in data:
            material.safety_stock = data['safety_stock']
        if 'supplier' in data:
            material.supplier = data['supplier']
        if 'supplier_code' in data:
            material.supplier_code = data['supplier_code']
        if 'unit_cost' in data:
            material.unit_cost = data['unit_cost']
        if 'status' in data:
            material.status = data['status']
            
        audit_log('update_material', 'material', material.id, before=before,
                  after=snapshot(material), details={'doc_no': material.code})
        db.session.commit()
            
        return {
            'id': material.id,
            'material_code': material.code,
            'name': material.name,
            'category_id': material.category_id,
            'message': '物料更新成功'
        }
    
    def delete(self, material_id):
        """删除物料"""
        db = get_db()
        app = get_app()
        MaterialCategory, Material, Warehouse, Location, Inventory, SerialNumber, _, _ = get_models()
        
        material = db.session.get(Material, material_id)
        if not material:
            return {'error': '物料不存在'}, 404
            
        # 检查是否有库存记录
        inventory = db.session.query(Inventory).filter(Inventory.material_id == material_id).first()
        if inventory:
            return {'error': '该物料存在库存记录，无法删除'}, 400
            
        # 检查是否有序列号记录
        serial_numbers = db.session.query(SerialNumber).filter(SerialNumber.material_id == material_id).all()
        if serial_numbers:
            return {'error': '该物料存在序列号记录，无法删除'}, 400
            
        from services.material_support import audit_log, snapshot
        before = snapshot(material)
        db.session.delete(material)
        audit_log('delete_material', 'material', material_id, before=before,
                  details={'code': before['code'], 'doc_no': before['code']})
        db.session.commit()
            
        return {'message': '物料删除成功'}
    
    def _serialize_material(self, material, db, inventory_map=None, serial_map=None, category_map=None, include_locations=True):
        """序列化物料对象；列表场景可传入批量预加载数据避免 N+1。"""
        MaterialCategory, Material, Warehouse, Location, Inventory, SerialNumber, _, _ = get_models()

        # 处理分类信息
        category = None
        if category_map is not None:
            category = category_map.get(material.category_id)
        elif hasattr(material, 'category') and material.category:
            category = material.category
        elif hasattr(material, 'category_id') and material.category_id:
            category = db.session.get(MaterialCategory, material.category_id)

        # 获取库存信息
        if inventory_map is not None:
            inventory = []
            total_quantity = inventory_map.get(material.id, 0)
        else:
            inventory = db.session.query(Inventory).filter(Inventory.material_id == material.id).all()
            total_quantity = sum([inv.quantity for inv in inventory])
        
        # 计算总价值
        total_value = total_quantity * (material.unit_cost or 0)
        
        # 检查是否低于安全库存（库存预警）
        safety_stock = material.safety_stock or 0
        is_low_stock = total_quantity < safety_stock
        
        # 获取序列号数量
        if serial_map is not None:
            serial_count = serial_map.get(material.id, 0)
        else:
            serial_count = db.session.query(SerialNumber).filter(SerialNumber.material_id == material.id).count()
        
        return {
            'id': material.id,
            'material_code': material.code,
            'name': material.name,
            'category_id': material.category_id,
            'category_name': category.name if category else '',
            'specification': material.spec,
            'unit': material.unit,
            'status': material.status,
            'description': material.description,
            'safety_stock': safety_stock,
            'supplier': material.supplier,
            'supplier_code': material.supplier_code,
            'unit_cost': material.unit_cost,
            'total_quantity': total_quantity,
            'total_value': total_value,
            'is_low_stock': is_low_stock,
            'serial_count': serial_count,
            'inventory_locations': [{
                'warehouse_name': db.session.get(Warehouse, inv.warehouse_id).name if db.session.get(Warehouse, inv.warehouse_id) else '',
                'location_name': db.session.get(Location, inv.location_id).name if db.session.get(Location, inv.location_id) else '',
                'quantity': inv.quantity
            } for inv in inventory],
            'created_at': to_utc_iso(material.created_at) if material.created_at else None
        }

class WarehouseResource(Resource):
    """仓库管理API"""

    method_decorators = {
        'get': [require_material_perm('material:warehouse_manage')],
        'post': [require_material_perm('material:warehouse_manage')],
        'put': [require_material_perm('material:warehouse_manage')],
        'delete': [require_material_perm('material:warehouse_manage')],
    }

    def get(self, warehouse_id=None):
        """获取仓库列表或单个仓库详情"""
        db = get_db()
        app = get_app()
        _, _, Warehouse, _, _, _, _, _ = get_models()
        
        if warehouse_id:
            warehouse = db.session.get(Warehouse, warehouse_id)
            if not warehouse:
                return {'error': '仓库不存在'}, 404
                
            return self._serialize_warehouse(warehouse)
            
        warehouses = db.session.query(Warehouse).all()
        return [self._serialize_warehouse(warehouse) for warehouse in warehouses]
    
    def post(self, warehouse_id=None):
        """创建仓库"""
        db = get_db()
        app = get_app()
        _, _, Warehouse, _, _, _, _, _ = get_models()
        
        data = request.get_json()
            
        # 验证必填字段
        required_fields = ['code', 'name']
        for field in required_fields:
            if field not in data or not data[field]:
                return {'error': f'字段{field}是必填的'}, 400
            
        # 检查仓库编码是否重复
        if db.session.query(Warehouse).filter_by(code=data['code']).first():
            return {'error': '仓库编码已存在'}, 400
            
        # 创建仓库
        warehouse = Warehouse(
            code=data['code'],
            name=data['name'],
            location=data.get('address', ''),
            contact=data.get('contact_person', ''),
            phone=data.get('contact_phone', ''),
            description=data.get('description', ''),
            status='active' if data.get('is_active', True) else 'inactive'
        )
            
        db.session.add(warehouse)
        db.session.commit()
            
        return {
            'id': warehouse.id,
            'code': warehouse.code,
            'name': warehouse.name,
            'message': '仓库创建成功'
        }, 201
    
    def put(self, warehouse_id):
        """更新仓库"""
        db = get_db()
        app = get_app()
        _, _, Warehouse, _, _, _, _, _ = get_models()
        
        warehouse = db.session.get(Warehouse, warehouse_id)
        if not warehouse:
            return {'error': '仓库不存在'}, 404
            
        data = request.get_json()
            
        # 更新字段
        if 'code' in data:
            # 检查编码是否重复（排除当前仓库）
            if db.session.query(Warehouse).filter(
                Warehouse.code == data['code'], 
                Warehouse.id != warehouse_id
            ).first():
                return {'error': '仓库编码已存在'}, 400
            warehouse.code = data['code']
            
        if 'name' in data:
            warehouse.name = data['name']
        if 'address' in data:
            warehouse.location = data['address']  # 将address映射到location字段
        if 'contact_person' in data:
            warehouse.contact = data['contact_person']  # 将contact_person映射到contact字段
        if 'contact_phone' in data:
            warehouse.phone = data['contact_phone']  # 将contact_phone映射到phone字段
        if 'description' in data:
            warehouse.description = data['description']
        if 'is_active' in data:
            warehouse.status = 'active' if data['is_active'] else 'inactive'

        db.session.commit()
            
        return {
            'id': warehouse.id,
            'code': warehouse.code,
            'name': warehouse.name,
            'message': '仓库更新成功'
        }
    
    def delete(self, warehouse_id):
        """删除仓库"""
        db = get_db()
        app = get_app()
        _, _, Warehouse, Location, Inventory, _, _, _ = get_models()
        
        warehouse = db.session.get(Warehouse, warehouse_id)
        if not warehouse:
            return {'error': '仓库不存在'}, 404
            
        # 检查是否有库位
        locations = db.session.query(Location).filter_by(warehouse_id=warehouse_id).all()
        if locations:
            return {'error': '该仓库下存在库位，无法删除'}, 400
            
        # 检查是否有库存记录
        inventory = db.session.query(Inventory).filter_by(warehouse_id=warehouse_id).first()
        if inventory:
            return {'error': '该仓库存在库存记录，无法删除'}, 400
            
        db.session.delete(warehouse)
        db.session.commit()
            
        return {'message': '仓库删除成功'}
    
    def _serialize_warehouse(self, warehouse):
        """序列化仓库对象"""
        return {
            'id': warehouse.id,
            'code': warehouse.code,
            'name': warehouse.name,
            'type': getattr(warehouse, 'type', 'normal') or 'normal',
            'address': warehouse.location,
            'contact_person': warehouse.contact,
            'contact_phone': warehouse.phone,
            'description': warehouse.description,
            'is_active': warehouse.status == 'active' if warehouse.status else True,
            'created_at': to_utc_iso(warehouse.created_at) if warehouse.created_at else None
        }

class LocationResource(Resource):
    """库位管理API"""

    method_decorators = {
        'get': [require_material_perm('material:warehouse_manage')],
        'post': [require_material_perm('material:warehouse_manage')],
        'put': [require_material_perm('material:warehouse_manage')],
        'delete': [require_material_perm('material:warehouse_manage')],
    }

    def get(self, location_id=None):
        """获取库位列表或单个库位详情"""
        db = get_db()
        app = get_app()
        
        # 在app上下文内获取模型
        from enhanced_app import Location, Warehouse
            
        if location_id:
            location = db.session.get(Location, location_id)
            if not location:
                return {'error': '库位不存在'}, 404
                
            return self._serialize_location(location, db)
            
        # 获取查询参数
        warehouse_id = request.args.get('warehouse_id')
            
        # 构建查询
        query = db.session.query(Location)
        if warehouse_id:
            query = query.filter_by(warehouse_id=warehouse_id)
            
        locations = query.all()
        return [self._serialize_location(location, db) for location in locations]
    
    def _serialize_location(self, location, db):
        """序列化库位对象"""
        # 获取关联的仓库信息
        warehouse = db.session.get(Warehouse, location.warehouse_id)
        return {
            'id': location.id,
            'warehouse_id': location.warehouse_id,
            'warehouse_name': warehouse.name if warehouse else None,
            'code': location.code,
            'name': location.name,
            'area': location.area,
            'zone': location.zone,
            'rack': location.rack,
            'level': location.level,
            'position': ' / '.join(str(part) for part in (
                location.area, location.zone, location.rack, location.level) if part),
            'capacity': location.capacity,
            'description': location.description,
            'created_at': to_utc_iso(location.created_at) if location.created_at else None,
            'updated_at': to_utc_iso(location.updated_at) if location.updated_at else None
        }
    
    def post(self, location_id=None):
        """创建库位"""
        db = get_db()
        app = get_app()
        MaterialCategory, Material, Warehouse, Location, Inventory, SerialNumber, InventoryTransaction, MaterialRelationship = get_models()
        
        data = request.get_json()
            
        # 验证必填字段
        required_fields = ['warehouse_id', 'code', 'name']
        for field in required_fields:
            if field not in data or not data[field]:
                return {'error': f'字段{field}是必填的'}, 400
            
        # 检查仓库是否存在
        warehouse = db.session.get(Warehouse, data['warehouse_id'])
        if not warehouse:
            return {'error': '仓库不存在'}, 400
            
        # 检查库位编码是否重复（在同一仓库内）
        if db.session.query(Location).filter_by(
            warehouse_id=data['warehouse_id'], 
            code=data['code']
        ).first():
            return {'error': '该仓库下库位编码已存在'}, 400
            
        # 创建库位
        location = Location(
            warehouse_id=data['warehouse_id'],
            code=data['code'],
            name=data['name'],
            area=data.get('area', ''),
            zone=data.get('zone', ''),
            rack=data.get('rack', ''),
            level=data.get('level', ''),
            capacity=data.get('capacity', 0),
            type=data.get('type', ''),
            status=data.get('status', 'active'),
            description=data.get('description', '')
        )
            
        db.session.add(location)
        db.session.commit()
            
        return {
            'id': location.id,
            'warehouse_id': location.warehouse_id,
            'warehouse_name': warehouse.name,
            'code': location.code,
            'name': location.name,
            'message': '库位创建成功'
        }, 201
    
    def put(self, location_id):
        """更新库位"""
        db = get_db()
        app = get_app()
        MaterialCategory, Material, Warehouse, Location, Inventory, SerialNumber, InventoryTransaction, MaterialRelationship = get_models()
        
        location = db.session.get(Location, location_id)
        if not location:
            return {'error': '库位不存在'}, 404
            
        data = request.get_json()
            
        # 更新字段
        if 'warehouse_id' in data:
            warehouse = db.session.get(Warehouse, data['warehouse_id'])
            if not warehouse:
                return {'error': '仓库不存在'}, 400
            location.warehouse_id = data['warehouse_id']
            
        if 'code' in data:
            # 检查编码是否重复（在同一仓库内，排除当前库位）
            if db.session.query(Location).filter(
                Location.warehouse_id == location.warehouse_id,
                Location.code == data['code'],
                Location.id != location_id
            ).first():
                return {'error': '该仓库下库位编码已存在'}, 400
            location.code = data['code']
            
        if 'name' in data:
            location.name = data['name']
        if 'area' in data:
            location.area = data['area']
        if 'shelf' in data:
            location.rack = data['shelf']  # 修正：使用正确的字段名
        if 'level' in data:
            location.level = data['level']
        if 'zone' in data:
            location.zone = data['zone']
        if 'rack' in data:
            location.rack = data['rack']
        if 'position' in data and data['position']:
            # position 仅为展示字段；兼容旧客户端时写入可用的区域字段。
            location.area = data['position']
        if 'capacity' in data:
            location.capacity = data['capacity']
        if 'description' in data:
            location.description = data['description']
            
        db.session.commit()
            
        return {
            'id': location.id,
            'warehouse_id': location.warehouse_id,
            'code': location.code,
            'name': location.name,
            'message': '库位更新成功'
        }
    
    def delete(self, location_id):
        """删除库位"""
        db = get_db()
        app = get_app()
        Location, _, Inventory, _, _, _, _, _ = get_models()
        
        location = db.session.get(Location, location_id)
        if not location:
            return {'error': '库位不存在'}, 404
            
        # 检查是否有库存记录
        inventory = db.session.query(Inventory).filter_by(location_id=location_id).first()
        if inventory:
            return {'error': '该库位存在库存记录，无法删除'}, 400
            
        db.session.delete(location)
        db.session.commit()
            
        return {'message': '库位删除成功'}

class InventoryResource(Resource):
    """库存管理API"""

    method_decorators = {
        'get': [require_material_perm('material:inventory_view')],
        'post': [require_material_perm('material:inventory_edit')],
        'put': [require_material_perm('material:inventory_edit')],
        'delete': [require_material_perm('material:inventory_edit')],
    }

    def get(self):
        """获取库存列表"""
        from enhanced_app import app, Inventory
        db = get_db()
        # 获取查询参数
        material_id = request.args.get('material_id')
        warehouse_id = request.args.get('warehouse_id')
        page, per_page = clamp_pagination(
            request.args.get('page'), request.args.get('per_page'), default_per_page=10)
            
        # 构建查询
        query = db.session.query(Inventory)
            
        if material_id:
            query = query.filter(Inventory.material_id == material_id)
        if warehouse_id:
            query = query.filter_by(warehouse_id=warehouse_id)
        from services.warehouse_scope import apply_warehouse_scope
        query = apply_warehouse_scope(query, Inventory)

        # 获取总数
        total = query.count()
            
        # 分页
        inventory_items = query.offset((page - 1) * per_page).limit(per_page).all()
            
        return {
            'inventory': [self._serialize_inventory(item, db) for item in inventory_items],
            'total': total,
            'page': page,
            'per_page': per_page
        }
    
    def post(self):
        """创建库存记录"""
        from enhanced_app import app
        db = get_db()
        data = request.get_json()
            
        # 验证必填字段
        required_fields = ['material_id', 'warehouse_id', 'quantity']
        for field in required_fields:
            if field not in data or not data[field]:
                return {'error': f'字段{field}是必填的'}, 400
            
        # 检查物料是否存在
        material = db.session.get(Material, data['material_id'])
        if not material:
            return {'error': '物料不存在'}, 400
            
        # 检查仓库是否存在
        warehouse = db.session.get(Warehouse, data['warehouse_id'])
        if not warehouse:
            return {'error': '仓库不存在'}, 400
            
        # 检查库位是否存在（库存记录必须指定库位）
        if data.get('location_id'):
            location = db.session.get(Location, data['location_id'])
            if not location:
                return {'error': '库位不存在'}, 400
        else:
            return {'error': '库存记录必须指定库位'}, 400
            
        # 创建库存记录
        inventory = Inventory(
            material_id=data['material_id'],
            warehouse_id=data['warehouse_id'],
            location_id=data.get('location_id'),
            quantity=data['quantity'],
            locked_quantity=data.get('locked_quantity', 0)
            # status字段已移除，不再支持
        )
            
        try:
            db.session.add(inventory)
            db.session.commit()
                
            # 创建入库交易记录
            transaction = InventoryTransaction(
                transaction_type='in',
                material_id=data['material_id'],
                warehouse_id=data['warehouse_id'],
                location_id=data.get('location_id'),
                quantity=data['quantity'],
                reference_no=f"INV_{inventory.id}",
                remarks=data.get('remarks', '') or data.get('notes', ''),
                created_by=self._resolve_created_by(data),
                created_at=naive_now()
            )
            db.session.add(transaction)
            db.session.commit()
                
            return self._serialize_inventory(inventory, db), 201
        except Exception as e:
            db.session.rollback()
            return {'error': f'创建库存记录失败: {str(e)}'}, 500
    
    def put(self, inventory_id):
        """更新库存记录"""
        from enhanced_app import app
        db = get_db()
        inventory = db.session.get(Inventory, inventory_id)
        if not inventory:
            return {'error': '库存记录不存在'}, 404
            
        data = request.get_json()
            
        # 更新字段
        if 'quantity' in data:
            inventory.quantity = data['quantity']
        if 'locked_quantity' in data:
            inventory.locked_quantity = data['locked_quantity']
        # status字段已移除，不再支持
        if 'location_id' in data:
            # 检查库位是否存在
            if data['location_id']:
                location = db.session.get(Location, data['location_id'])
                if not location:
                    return {'error': '库位不存在'}, 400
            inventory.location_id = data['location_id']
            
        try:
            db.session.commit()
            return self._serialize_inventory(inventory, db)
        except Exception as e:
            db.session.rollback()
            return {'error': f'更新库存记录失败: {str(e)}'}, 500
    
    def delete(self, inventory_id):
        """删除库存记录"""
        from enhanced_app import app
        db = get_db()
        inventory = db.session.get(Inventory, inventory_id)
        if not inventory:
            return {'error': '库存记录不存在'}, 404
            
        # 检查是否有交易记录
        transactions = db.session.query(InventoryTransaction).filter(
            InventoryTransaction.warehouse_id == inventory.warehouse_id,
            InventoryTransaction.material_id == inventory.material_id
        ).count()
            
        if transactions > 0:
            return {'error': '存在交易记录的库存不能删除'}, 400
            
        try:
            db.session.delete(inventory)
            db.session.commit()
            return {'message': '库存记录删除成功'}
        except Exception as e:
            db.session.rollback()
            return {'error': f'删除库存记录失败: {str(e)}'}, 500
    
    def _serialize_inventory(self, inventory, db):
        """序列化库存对象"""
        from enhanced_app import Material, Warehouse, Location
        material = db.session.get(Material, inventory.material_id)
        warehouse = db.session.get(Warehouse, inventory.warehouse_id)
        location = db.session.get(Location, inventory.location_id) if inventory.location_id else None
        
        return {
            'id': inventory.id,
            'material_id': inventory.material_id,
            'material_code': material.code if material else '',
            'material_name': material.name if material else '',
            'warehouse_id': inventory.warehouse_id,
            'warehouse_name': warehouse.name if warehouse else '',
            'location_id': inventory.location_id,
            'location_name': location.name if location else '',
            'quantity': float(inventory.quantity),
            'locked_quantity': float(inventory.locked_quantity),
            'available_quantity': float(inventory.quantity - inventory.locked_quantity),
            'last_updated': to_utc_iso(inventory.updated_at) if inventory.updated_at else None
        }

class InventoryStatsResource(Resource):
    """库存统计API"""

    method_decorators = {'get': [require_material_perm('material:view_reports')]}

    def get(self):
        """获取库存统计数据"""
        try:
            from enhanced_app import app, Inventory, Material, Warehouse
            db = get_db()

            try:
                total_materials = db.session.query(Inventory).distinct(Inventory.material_id).count()
            except:
                total_materials = 0

            try:
                total_quantity = db.session.query(db.func.sum(Inventory.quantity)).scalar() or 0
            except:
                total_quantity = 0

            try:
                total_warehouses = db.session.query(Warehouse).count()
            except:
                total_warehouses = 0

            return {
                'stats': {
                    'total_materials': total_materials,
                    'total_quantity': float(total_quantity),
                    'low_stock_count': 0,
                    'total_warehouses': total_warehouses
                }
            }
        except Exception as e:
            import logging
            logging.error(f"Error getting inventory stats: {str(e)}")
            return {'stats': {'total_materials': 0, 'total_quantity': 0, 'low_stock_count': 0, 'total_warehouses': 0}}


class InventoryTransactionResource(Resource):
    """库存交易管理API"""

    method_decorators = {
        'get': [require_material_perm('material:inventory_view')],
        'post': [require_material_perm('material:inventory_edit')],
        'put': [require_material_perm('material:inventory_edit')],
        'delete': [require_material_perm('material:inventory_edit')],
    }

    def get(self, transaction_id=None):
        """获取库存交易记录"""
        from enhanced_app import app
        db = get_db()
        MaterialCategory, Material, Warehouse, Location, Inventory, SerialNumber, InventoryTransaction, _ = get_models()
        if transaction_id:
            transaction = db.session.get(InventoryTransaction, transaction_id)
            if not transaction:
                return {'error': '交易记录不存在'}, 404
                
            return self._serialize_transaction(transaction, db)
            
        # 获取查询参数
        material_id = request.args.get('material_id')
        transaction_type = request.args.get('transaction_type')
            
        # 构建查询
        query = db.session.query(InventoryTransaction)
            
        if material_id:
            query = query.filter(InventoryTransaction.material_id == material_id)
        if transaction_type:
            query = query.filter_by(transaction_type=transaction_type)
            
        # 按时间倒序排列
        transactions = query.order_by(InventoryTransaction.created_at.desc()).limit(100).all()
        return [self._serialize_transaction(transaction, db) for transaction in transactions]
    
    def post(self, transaction_id=None):
        """创建库存交易（入库、出库、调拨）——统一收敛至 post_stock()（D-03/D-04/D-09）"""
        from enhanced_app import app
        from services.stock_service import post_stock, pick_fefo
        from services.material_support import MaterialError, qty as _qty, price as _price, next_doc_no
        from models.materials_flow import StockDocument
        db = get_db()
        MaterialCategory, Material, Warehouse, Location, Inventory, SerialNumber, InventoryTransaction, _ = get_models()
        data = request.get_json() or {}

        required_fields = ['transaction_type', 'material_id', 'warehouse_id', 'quantity']
        for field in required_fields:
            if field not in data or not data[field]:
                return {'error': f'字段{field}是必填的', 'code': 'VALIDATION_ERROR'}, 400

        if data['transaction_type'] not in ('in', 'out', 'transfer'):
            return {'error': '交易类型必须是以下之一: [\'in\', \'out\', \'transfer\']',
                    'code': 'VALIDATION_ERROR'}, 400

        idempotency_key = request.headers.get('Idempotency-Key') or data.get('idempotency_key')
        doc_no = data.get('reference_no') or next_doc_no(StockDocument, StockDocument.doc_no,
                                                        {'in': 'IN', 'out': 'OUT', 'transfer': 'TRF'}[data['transaction_type']])
        quantity = _qty(data['quantity'])
        if quantity <= 0:
            return {'error': '交易数量必须大于 0', 'code': 'VALIDATION_ERROR'}, 400

        sn_value = data.get('serial_number')
        sn_list = data.get('serial_numbers') or ([sn_value] if sn_value else [])
        base_line = {
            'material_id': data['material_id'],
            'warehouse_id': data['warehouse_id'],
            'location_id': data.get('location_id'),
            'direction': 'in' if data['transaction_type'] == 'in' else 'out',
            'quantity': quantity,
            'unit_cost': _price(data.get('unit_cost') or 0),
            'batch_no': data.get('batch_no') or '',
            'serial_numbers': sn_list,
            'qc_status': data.get('qc_status') or 'released',
            'expiry_date': data.get('expiry_date'),
            'manufacture_date': data.get('manufacture_date'),
            'supplier_id': data.get('supplier_id'),
            'supplier_lot_no': data.get('supplier_lot_no'),
            'reason': data.get('remarks') or data.get('notes'),
        }

        try:
            if data['transaction_type'] == 'in':
                lines = [base_line]
                doc_type = 'in'
            elif data['transaction_type'] == 'out':
                # 未指定库位时按 FEFO 自动拣配（支持跨库位分批）
                lines = []
                remaining = quantity
                plan = pick_fefo(data['material_id'], data['warehouse_id'], quantity,
                                 location_id=data.get('location_id'),
                                 batch_no=data.get('batch_no') or None)
                for inv, take, batch in plan:
                    lines.append(dict(base_line, location_id=inv.location_id,
                                      batch_no=inv.batch_no or '', quantity=take,
                                      unit_cost=_price(data.get('unit_cost') or inv.unit_cost or 0)))
                doc_type = 'out'
            else:
                if not data.get('to_warehouse_id') or not data.get('to_location_id'):
                    return {'error': '调拨交易必须指定目标仓库和目标库位',
                            'code': 'VALIDATION_ERROR'}, 400
                plan = pick_fefo(data['material_id'], data['warehouse_id'], quantity,
                                 location_id=data.get('location_id'),
                                 batch_no=data.get('batch_no') or None)
                lines = [dict(base_line, location_id=inv.location_id,
                              batch_no=inv.batch_no or '', quantity=take,
                              unit_cost=_price(data.get('unit_cost') or inv.unit_cost or 0),
                              direction='out') for inv, take, _ in plan]
                lines += [dict(base_line, warehouse_id=data['to_warehouse_id'],
                               location_id=data['to_location_id'], batch_no=data.get('batch_no') or '',
                               direction='in', quantity=take) for _, take, _ in plan]
                doc_type = 'transfer'

            result = post_stock(doc_no, doc_type, lines,
                                operator_id=self._resolve_created_by(data),
                                idempotency_key=idempotency_key,
                                remark=data.get('remarks') or data.get('notes') or '')
            if result.get('idempotent'):
                doc = db.session.get(StockDocument, result['document_id'])
                existing_tx = db.session.query(InventoryTransaction).filter_by(
                    reference_no=doc.doc_no if doc else doc_no).first()
                return {
                    'id': existing_tx.id if existing_tx else None,
                    'transaction_type': data['transaction_type'],
                    'material_id': data['material_id'],
                    'doc_no': doc.doc_no if doc else doc_no,
                    'idempotent': True,
                    'message': '幂等命中，返回原过账结果',
                }, 200
            tx = db.session.get(InventoryTransaction, result['transaction_ids'][0])
            material = db.session.get(Material, data['material_id'])
            return {
                'id': tx.id if tx else None,
                'transaction_type': data['transaction_type'],
                'material_id': data['material_id'],
                'material_name': material.name if material else '',
                'doc_no': doc_no,
                'message': '库存交易创建成功',
            }, 201
        except MaterialError as e:
            db.session.rollback()
            return e.to_response()
        except Exception as e:
            db.session.rollback()
            return {'error': f'库存操作失败: {str(e)}', 'code': 'VALIDATION_ERROR'}, 400
    
    @staticmethod
    def _resolve_created_by(data):
        """解析创建人ID，优先使用请求数据，否则取当前登录用户"""
        value = data.get('created_by')
        if value is None:
            try:
                from flask_jwt_extended import get_jwt_identity
                value = get_jwt_identity()
            except Exception:
                value = None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None
    
    def put(self, transaction_id):
        """更新库存交易记录"""
        from enhanced_app import app
        db = get_db()
        transaction = db.session.get(InventoryTransaction, transaction_id)
        if not transaction:
            return {'error': '交易记录不存在'}, 404
            
        data = request.get_json()
            
        # 更新字段
        if 'remarks' in data:
            transaction.remarks = data['remarks']
        if 'reference_no' in data:
            transaction.reference_no = data['reference_no']
        elif 'reference_id' in data:
            transaction.reference_no = data['reference_id']
        if 'status' in data:
            transaction.status = data['status']
            
        try:
            db.session.commit()
            return self._serialize_transaction(transaction, db)
        except Exception as e:
            db.session.rollback()
            return {'error': f'更新交易记录失败: {str(e)}'}, 500
    
    def delete(self, transaction_id):
        """禁止物理删除已过账流水（D-02），改走红字冲销。"""
        from enhanced_app import app
        db = get_db()
        transaction = db.session.get(InventoryTransaction, transaction_id)
        if not transaction:
            return {'error': '交易记录不存在', 'code': 'NOT_FOUND'}, 404
        return {
            'error': '库存流水为不可变账，禁止物理删除；请通过红字冲销单纠正',
            'code': 'TRANSACTION_IMMUTABLE',
            'details': {'transaction_id': transaction_id,
                        'reference_no': transaction.reference_no,
                        'suggestion': 'POST /api/materials/stock-documents/{id}/reverse'},
        }, 409
    
    def _serialize_transaction(self, transaction, db):
        """序列化交易对象"""
        MaterialCategory, Material, Warehouse, Location, Inventory, SerialNumber, InventoryTransaction, _ = get_models()
        material = db.session.get(Material, transaction.material_id)
        warehouse = db.session.get(Warehouse, transaction.warehouse_id) if transaction.warehouse_id else None
        location = db.session.get(Location, transaction.location_id) if transaction.location_id else None
        
        return {
            'id': transaction.id,
            'transaction_type': transaction.transaction_type,
            'transaction_type_cn': self._get_transaction_type_cn(transaction.transaction_type),
            'material_id': transaction.material_id,
            'material_code': material.code if material else '',
            'material_name': material.name if material else '',
            'warehouse_id': transaction.warehouse_id,
            'warehouse_name': warehouse.name if warehouse else '',
            'location_id': transaction.location_id,
            'location_name': location.name if location else '',
            'quantity': float(transaction.quantity or 0),
            'unit_cost': float(transaction.unit_cost or 0),
            'total_cost': float(transaction.total_cost or 0),
            'reference_no': transaction.reference_no,
            'status': transaction.status,
            'remarks': transaction.remarks,
            'created_by': transaction.created_by,
            'created_at': to_utc_iso(transaction.created_at) if transaction.created_at else None
        }
    
    def _get_transaction_type_cn(self, transaction_type):
        """获取交易类型中文描述"""
        type_map = {
            'in': '入库',
            'out': '出库',
            'transfer': '调拨'
        }
        return type_map.get(transaction_type, transaction_type)

class SerialNumberResource(Resource):
    """序列号管理API"""

    method_decorators = {
        'get': [require_material_perm('material:serial_manage')],
        'post': [require_material_perm('material:serial_manage')],
        'put': [require_material_perm('material:serial_manage')],
        'delete': [require_material_perm('material:serial_manage')],
    }

    def get(self, serial_number_id=None):
        """获取序列号信息"""
        from enhanced_app import app, SerialNumber
        db = get_db()
        if serial_number_id:
            serial_number = db.session.get(SerialNumber, serial_number_id)
            if not serial_number:
                return {'error': '序列号不存在'}, 404
                
            return self._serialize_serial_number(serial_number, db)
            
        # 获取查询参数
        material_id = request.args.get('material_id')
        status = request.args.get('status')
            
        # 构建查询
        query = db.session.query(SerialNumber)
            
        if material_id:
            query = query.filter(SerialNumber.material_id == material_id)
        if status:
            query = query.filter_by(status=status)
            
        serial_numbers = query.all()
        return [self._serialize_serial_number(sn, db) for sn in serial_numbers]
    
    def post(self, serial_number_id=None):
        """创建序列号"""
        from enhanced_app import app
        db = get_db()
        data = request.get_json()
            
        # 验证必填字段
        required_fields = ['serial_number', 'material_id']
        for field in required_fields:
            if field not in data or not data[field]:
                return {'error': f'字段{field}是必填的'}, 400
            
        # 检查序列号是否重复
        if db.session.query(SerialNumber).filter_by(serial_number=data['serial_number']).first():
            return {'error': '序列号已存在'}, 400
            
        # 检查物料是否存在
        material = db.session.get(Material, data['material_id'])
        if not material:
            return {'error': '物料不存在'}, 400
            
        # 创建序列号
        serial_number = SerialNumber(
            serial_number=data['serial_number'],
            material_id=data['material_id'],
            status=data.get('current_status', 'in_stock'),
            warehouse_id=data.get('warehouse_id'),
            location_id=data.get('current_location_id') or data.get('location_id')
        )
            
        db.session.add(serial_number)
        db.session.commit()
            
        return {
            'id': serial_number.id,
            'serial_number': serial_number.serial_number,
            'material_id': serial_number.material_id,
            'material_name': material.name,
            'message': '序列号创建成功'
        }, 201
    
    def put(self, serial_number_id):
        """更新序列号"""
        from enhanced_app import app
        db = get_db()
        serial_number = db.session.get(SerialNumber, serial_number_id)
        if not serial_number:
            return {'error': '序列号不存在'}, 404
            
        data = request.get_json()
            
        # 更新字段
        if 'serial_number' in data:
            # 检查序列号是否重复（排除当前序列号）
            if db.session.query(SerialNumber).filter(
                SerialNumber.serial_number == data['serial_number'],
                SerialNumber.id != serial_number_id
            ).first():
                return {'error': '序列号已存在'}, 400
            serial_number.serial_number = data['serial_number']
            
        if 'material_id' in data:
            material = db.session.get(Material, data['material_id'])
            if not material:
                return {'error': '物料不存在'}, 400
            serial_number.material_id = data['material_id']
            
        if 'current_status' in data:
            serial_number.status = data['current_status']
        elif 'status' in data:
            serial_number.status = data['status']
        if 'current_location_id' in data:
            serial_number.location_id = data['current_location_id']
        elif 'location_id' in data:
            serial_number.location_id = data['location_id']
        if 'warehouse_id' in data:
            serial_number.warehouse_id = data['warehouse_id']
            
        db.session.commit()
            
        return {
            'id': serial_number.id,
            'serial_number': serial_number.serial_number,
            'material_id': serial_number.material_id,
            'message': '序列号更新成功'
        }
    
    def delete(self, serial_number_id):
        """删除序列号"""
        from enhanced_app import app
        db = get_db()
        serial_number = db.session.get(SerialNumber, serial_number_id)
        if not serial_number:
            return {'error': '序列号不存在'}, 404
            
        # 检查序列号是否被使用（已关联交易记录）
        if serial_number.transaction_id:
            return {'error': '序列号已被使用，无法删除'}, 400
            
        try:
            db.session.delete(serial_number)
            db.session.commit()
            return {'message': '序列号删除成功'}
        except Exception as e:
            db.session.rollback()
            return {'error': f'删除序列号失败: {str(e)}'}, 500
    
    def _serialize_serial_number(self, serial_number, db):
        """序列化序列号对象"""
        material = db.session.get(Material, serial_number.material_id)
        location = db.session.get(Location, serial_number.location_id) if serial_number.location_id else None
        warehouse = db.session.get(Warehouse, serial_number.warehouse_id) if serial_number.warehouse_id else None
        
        return {
            'id': serial_number.id,
            'serial_number': serial_number.serial_number,
            'material_id': serial_number.material_id,
            'material_code': material.code if material else '',
            'material_name': material.name if material else '',
            'current_status': serial_number.status,
            'status': serial_number.status,
            'warehouse_id': serial_number.warehouse_id,
            'warehouse_name': warehouse.name if warehouse else '',
            'current_location_id': serial_number.location_id,
            'current_location': location.name if location else '',
            'current_location_name': location.name if location else '',
            'transaction_id': serial_number.transaction_id,
            'created_at': to_utc_iso(serial_number.created_at) if serial_number.created_at else None,
            'updated_at': to_utc_iso(serial_number.updated_at) if serial_number.updated_at else None
        }

class MaterialRelationshipResource(Resource):
    """物料关系管理API"""

    method_decorators = {
        'get': [require_material_perm('material:view')],
        'post': [require_material_perm('material:edit')],
        'put': [require_material_perm('material:edit')],
        'delete': [require_material_perm('material:delete')],
    }

    def get(self, relationship_id=None):
        """获取物料关系"""
        from enhanced_app import app, MaterialRelationship
        db = get_db()
        if relationship_id:
            relationship = db.session.get(MaterialRelationship, relationship_id)
            if not relationship:
                return {'error': '关系记录不存在'}, 404
                
            return self._serialize_relationship(relationship, db)
            
        # 获取查询参数
        source_material_id = request.args.get('source_material_id', type=int)
        target_material_id = request.args.get('target_material_id', type=int)
            
        # 构建查询
        query = db.session.query(MaterialRelationship)
            
        if source_material_id:
            query = query.filter_by(source_material_id=source_material_id)
        if target_material_id:
            query = query.filter_by(target_material_id=target_material_id)
            
        relationships = query.all()
        return [self._serialize_relationship(rel, db) for rel in relationships]
    
    def post(self, relationship_id=None):
        """创建物料关系"""
        from enhanced_app import app
        db = get_db()
        data = request.get_json()
            
        # 验证必填字段
        required_fields = ['source_material_id', 'target_material_id', 'relationship_type']
        for field in required_fields:
            if field not in data or not data[field]:
                return {'error': f'字段{field}是必填的'}, 400
            
        # D-06：去重必须包含 relationship_type
        existing_relationship = db.session.query(MaterialRelationship).filter_by(
            source_material_id=data['source_material_id'],
            target_material_id=data['target_material_id'],
            relationship_type=data['relationship_type'],
        ).first()
            
        if existing_relationship:
            return {'error': '该物料关系已存在'}, 400
            
        # 创建关系
        relationship = MaterialRelationship(
            source_material_id=data['source_material_id'],
            target_material_id=data['target_material_id'],
            relationship_type=data['relationship_type'],
            quantity=data.get('quantity', 1.0),
            description=data.get('description', '')
        )
            
        try:
            db.session.add(relationship)
            db.session.commit()
                
            return {
                'id': relationship.id,
                'source_material_id': relationship.source_material_id,
                'target_material_id': relationship.target_material_id,
                'message': '物料关系创建成功'
            }, 201
        except Exception as e:
            db.session.rollback()
            return {'error': f'创建物料关系失败: {str(e)}'}, 500
    
    def put(self, relationship_id):
        """更新物料关系"""
        from enhanced_app import app
        db = get_db()
        relationship = db.session.get(MaterialRelationship, relationship_id)
        if not relationship:
            return {'error': '关系记录不存在'}, 404
            
        data = request.get_json()
            
        # 更新字段
        if 'relationship_type' in data:
            relationship.relationship_type = data['relationship_type']
        if 'quantity' in data:
            relationship.quantity = data['quantity']
        if 'description' in data:
            relationship.description = data['description']
            
        try:
            db.session.commit()
            return {
                'id': relationship.id,
                'source_material_id': relationship.source_material_id,
                'target_material_id': relationship.target_material_id,
                'relationship_type': relationship.relationship_type,
                'quantity': relationship.quantity,
                'description': relationship.description,
                'message': '物料关系更新成功'
            }
        except Exception as e:
            db.session.rollback()
            return {'error': f'更新物料关系失败: {str(e)}'}, 500
    
    def delete(self, relationship_id):
        """删除物料关系"""
        from enhanced_app import app
        db = get_db()
        relationship = db.session.get(MaterialRelationship, relationship_id)
        if not relationship:
            return {'error': '关系记录不存在'}, 404
            
        try:
            db.session.delete(relationship)
            db.session.commit()
            return {'message': '物料关系删除成功'}
        except Exception as e:
            db.session.rollback()
            return {'error': f'删除物料关系失败: {str(e)}'}, 500
    
    def _serialize_relationship(self, relationship, db):
        """序列化关系对象"""
        return {
            'id': relationship.id,
            'source_material_id': relationship.source_material_id,
            'target_material_id': relationship.target_material_id,
            'relationship_type': relationship.relationship_type,
            'quantity': float(relationship.quantity),
            'description': relationship.description,
            'created_at': to_utc_iso(relationship.created_at) if relationship.created_at else None
        }

class SerialNumberTraceResource(Resource):
    """序列号溯源API"""

    method_decorators = {'get': [require_material_perm('material:serial_manage')]}

    def get(self, serial_number):
        """获取序列号全链路轨迹"""
        from enhanced_app import app
        db = get_db()
            
        # 查找序列号
        serial_number_obj = db.session.query(SerialNumber).filter_by(serial_number=serial_number).first()
        if not serial_number_obj:
            return {'error': '序列号不存在'}, 404
            
        # 获取序列号基本信息
        material = db.session.get(Material, serial_number_obj.material_id)
        current_location = db.session.get(Location, serial_number_obj.location_id) if serial_number_obj.location_id else None
        current_warehouse = db.session.get(Warehouse, serial_number_obj.warehouse_id) if serial_number_obj.warehouse_id else None
            
        # D-08：基于 erp_sn_events 精准单件事件轨迹，不再混入同物料交易
        from models.materials_flow import SnEvent, SnBinding
        events = db.session.query(SnEvent).filter_by(
            serial_number=serial_number
        ).order_by(SnEvent.event_time.asc(), SnEvent.id.asc()).all()
        bindings = db.session.query(SnBinding).filter(
            (SnBinding.serial_number == serial_number) |
            (SnBinding.parent_sn == serial_number)
        ).order_by(SnBinding.created_at.desc()).all()

        return {
            'serial_number': serial_number_obj.serial_number,
            'material_info': {
                'material_code': material.code if material else '',
                'material_name': material.name if material else '',
                'specification': material.spec if material else '',
                'brand': getattr(material, 'brand', '') if material else ''
            },
            'current_status': serial_number_obj.status,
            'current_location': current_location.name if current_location else '',
            'current_warehouse': current_warehouse.name if current_warehouse else '',
            'batch_no': serial_number_obj.batch_no,
            'warranty_start': to_utc_iso(serial_number_obj.warranty_start),
            'warranty_end': to_utc_iso(serial_number_obj.warranty_end),
            'event_history': [e.to_dict() for e in events],
            'transaction_history': [{
                'transaction_type': e.event_type,
                'transaction_type_cn': e.event_type,
                'reference_no': e.doc_no,
                'from_status': e.from_status,
                'to_status': e.to_status,
                'from_location': e.from_location,
                'to_location': e.to_location,
                'created_by': e.operator_id,
                'created_at': to_utc_iso(e.event_time),
            } for e in events],
            'relationship_history': [b.to_dict() for b in bindings],
        }
    
    def _serialize_transaction_for_trace(self, transaction, db):
        """序列化交易记录用于溯源"""
        material = db.session.get(Material, transaction.material_id)
        warehouse = db.session.get(Warehouse, transaction.warehouse_id) if transaction.warehouse_id else None
        
        return {
            'transaction_type': transaction.transaction_type,
            'transaction_type_cn': self._get_transaction_type_cn(transaction.transaction_type),
            'material_name': material.name if material else '',
            'warehouse_name': warehouse.name if warehouse else '',
            'quantity': float(transaction.quantity or 0),
            'reference_no': transaction.reference_no,
            'remarks': transaction.remarks,
            'created_by': transaction.created_by,
            'created_at': to_utc_iso(transaction.created_at) if transaction.created_at else None
        }
    
    def _serialize_relationship_for_trace(self, relationship, db):
        """序列化关系记录用于溯源"""
        return {
            'source_material_id': relationship.source_material_id,
            'target_material_id': relationship.target_material_id,
            'relationship_type': relationship.relationship_type,
            'quantity': float(relationship.quantity),
            'description': relationship.description,
            'created_at': to_utc_iso(relationship.created_at) if relationship.created_at else None
        }
    
    def _get_transaction_type_cn(self, transaction_type):
        """获取交易类型中文描述"""
        type_map = {
            'in': '入库',
            'out': '出库',
            'transfer': '调拨'
        }
        return type_map.get(transaction_type, transaction_type)

class MaterialReportResource(Resource):
    """物料报表API"""

    method_decorators = {'get': [require_material_perm('material:view_reports')]}

    def get(self):
        """获取库存汇总报表"""
        from enhanced_app import app
        db = get_db()
        # get_models() 返回顺序: MaterialCategory, Material, Warehouse, Location, Inventory, SerialNumber, InventoryTransaction, MaterialRelationship
        MaterialCategory, Material, Warehouse, _, Inventory, _, _, _ = get_models()
            
        # 获取查询参数
        category_id = request.args.get('category_id')
        warehouse_id = request.args.get('warehouse_id')
            
        # 构建查询
        query = db.session.query(
            Material.code.label('material_code'),
            Material.name,
            MaterialCategory.name.label('category_name'),
            Warehouse.name.label('warehouse_name'),
            func.sum(Inventory.quantity).label('total_quantity'),
            func.sum(Inventory.locked_quantity).label('total_locked'),
            func.sum(Inventory.quantity - Inventory.locked_quantity).label('available_quantity')
        ).join(
            MaterialCategory, Material.category_id == MaterialCategory.id
        ).join(
            Inventory, Material.id == Inventory.material_id
        ).join(
            Warehouse, Inventory.warehouse_id == Warehouse.id
        ).group_by(
            Material.code, Material.name, MaterialCategory.name, Warehouse.name
        )
            
        if category_id:
            query = query.filter(Material.category_id == category_id)
        if warehouse_id:
            query = query.filter(Inventory.warehouse_id == warehouse_id)
            
        results = query.all()
            
        return [{
            'material_code': row.material_code,
            'material_name': row.name,
            'category_name': row.category_name,
            'warehouse_name': row.warehouse_name,
            'total_quantity': float(row.total_quantity or 0),
            'locked_quantity': float(row.total_locked or 0),
            'available_quantity': float(row.available_quantity or 0)
        } for row in results]

class MaterialFlowReportResource(Resource):
    """物料流水报表API"""

    method_decorators = {'get': [require_material_perm('material:view_reports')]}

    def get(self):
        """获取物料流水报表"""
        from enhanced_app import app
        db = get_db()
        MaterialCategory, Material, Warehouse, Location, Inventory, SerialNumber, InventoryTransaction, _ = get_models()
            
        # 获取查询参数
        material_id = request.args.get('material_id')
        start_date = request.args.get('start_date')
        end_date = request.args.get('end_date')
        transaction_type = request.args.get('transaction_type')
            
        # 构建查询
        query = db.session.query(InventoryTransaction)
            
        if material_id:
            query = query.filter(InventoryTransaction.material_id == material_id)
        if transaction_type:
            query = query.filter_by(transaction_type=transaction_type)
        if start_date:
            query = query.filter(InventoryTransaction.created_at >= start_date)
        if end_date:
            query = query.filter(InventoryTransaction.created_at <= end_date)
            
        # 按时间倒序排列
        transactions = query.order_by(InventoryTransaction.created_at.desc()).limit(500).all()
            
        return [self._serialize_transaction_for_report(t, db) for t in transactions]
    
    def _serialize_transaction_for_report(self, transaction, db):
        """序列化交易记录用于报表"""
        MaterialCategory, Material, Warehouse, Location, Inventory, SerialNumber, InventoryTransaction, _ = get_models()
        material = db.session.get(Material, transaction.material_id)
        warehouse = db.session.get(Warehouse, transaction.warehouse_id) if transaction.warehouse_id else None
        location = db.session.get(Location, transaction.location_id) if transaction.location_id else None
        
        return {
            'transaction_id': transaction.id,
            'transaction_type': transaction.transaction_type,
            'transaction_type_cn': self._get_transaction_type_cn(transaction.transaction_type),
            'material_code': material.code if material else '',
            'material_name': material.name if material else '',
            'warehouse_name': warehouse.name if warehouse else '',
            'location_name': location.name if location else '',
            'quantity': float(transaction.quantity or 0),
            'reference_no': transaction.reference_no,
            'remarks': transaction.remarks,
            'created_by': transaction.created_by,
            'created_at': to_utc_iso(transaction.created_at) if transaction.created_at else None
        }
    
    def _get_transaction_type_cn(self, transaction_type):
        """获取交易类型中文描述"""
        type_map = {
            'in': '入库',
            'out': '出库',
            'transfer': '调拨'
        }
        return type_map.get(transaction_type, transaction_type)

class MaterialAlertReportResource(Resource):
    """物料预警报表API"""

    method_decorators = {'get': [require_material_perm('material:view_reports')]}

    def get(self):
        """获取物料预警报表（与 /alerts 统一基于 erp_inventory_alerts，修复 D-01）"""
        from enhanced_app import app, MaterialCategory
        from models.materials_flow import InventoryAlert
        db = get_db()

        alert_type = request.args.get('alert_type')
        warehouse_id = request.args.get('warehouse_id')
        category_id = request.args.get('category_id')
        status = request.args.get('status', 'active')

        query = db.session.query(InventoryAlert, Material, Warehouse, MaterialCategory).outerjoin(
            Material, InventoryAlert.material_id == Material.id
        ).outerjoin(Warehouse, InventoryAlert.warehouse_id == Warehouse.id
        ).outerjoin(MaterialCategory, Material.category_id == MaterialCategory.id)
        if status:
            query = query.filter(InventoryAlert.status == status)
        if alert_type:
            query = query.filter(InventoryAlert.alert_type == alert_type)
        if warehouse_id:
            query = query.filter(InventoryAlert.warehouse_id == warehouse_id)
        if category_id:
            query = query.filter(Material.category_id == category_id)
        rows = query.order_by(InventoryAlert.last_triggered_at.desc()).limit(500).all()

        def serialize(alert, material, warehouse, category):
            return {
                'id': alert.id,
                'alert_type': alert.alert_type,
                'alert_type_cn': self._ALERT_CN.get(alert.alert_type, alert.alert_type),
                'severity': alert.severity,
                'status': alert.status,
                'material_code': material.code if material else '',
                'material_name': material.name if material else '',
                'category_name': category.name if category else '',
                'warehouse_name': warehouse.name if warehouse else '',
                'current_stock': float(alert.current_value or 0),
                'threshold_value': float(alert.threshold_value or 0),
                'safety_stock': float(alert.threshold_value or 0) if alert.alert_type == 'low_stock' else 0,
                'max_stock': float(alert.threshold_value or 0) if alert.alert_type == 'over_stock' else 0,
                'message': alert.message,
                'title': alert.title,
                'created_at': to_utc_iso(alert.first_triggered_at),
            }

        data = [serialize(a, m, w, c) for a, m, w, c in rows]
        if alert_type:
            return data
        return {
            'low_stock_alerts': [x for x in data if x['alert_type'] == 'low_stock'],
            'over_stock_alerts': [x for x in data if x['alert_type'] == 'over_stock'],
            'stagnant_alerts': [x for x in data if x['alert_type'] == 'stagnant'],
            'alerts': data,
            'total': len(data),
        }

    _ALERT_CN = {
        'low_stock': '低库存预警', 'over_stock': '超储预警', 'stagnant': '呆滞料预警',
        'reorder_point': '再订货点预警', 'expiry': '临期/过期预警',
        'qc_timeout': '质检超期', 'po_overdue': '采购逾期',
        'transfer_timeout': '调拨在途超时', 'check_variance': '盘点差异未闭环',
        'cert_expiry': '供应商资质到期', 'return_overdue': '退料逾期',
        'sn_anomaly': '序列号异常',
    }
    
    def _serialize_low_stock_alert(self, row):
        """序列化低库存预警数据"""
        return {
            'material_code': row.material_code,
            'material_name': row.name,
            'category_name': row.category_name,
            'warehouse_name': row.warehouse_name,
            'safety_stock': float(getattr(row, 'safety_stock', 0)),
            'min_stock': float(getattr(row, 'min_stock', 0)),
            'current_stock': float(row.current_stock or 0),
            'alert_type': '低库存预警',
            'severity': 'high' if float(row.current_stock or 0) <= 0 else 'medium'
        }
    
    def _serialize_over_stock_alert(self, row):
        """序列化超储预警数据"""
        return {
            'material_code': row.material_code,
            'material_name': row.name,
            'category_name': row.category_name,
            'warehouse_name': row.warehouse_name,
            'max_stock': float(getattr(row, 'max_stock', 0)),
            'current_stock': float(row.current_stock or 0),
            'alert_type': '超储预警',
            'severity': 'medium'
        }
    
    def _serialize_stagnant_alert(self, row):
        """序列化呆滞料预警数据"""
        return {
            'material_code': row.material_code,
            'material_name': row.name,
            'category_name': row.category_name,
            'warehouse_name': row.warehouse_name,
            'last_transaction_date': row.last_transaction_date.isoformat() if getattr(row, 'last_transaction_date', None) else '无交易记录',
            'current_stock': float(row.current_stock or 0),
            'alert_type': '呆滞料预警',
            'severity': 'low'
        }
    
    def _serialize_transaction_for_report(self, transaction, db):
        """序列化交易记录用于报表"""
        material = db.session.get(Material, transaction.material_id)
        warehouse = db.session.get(Warehouse, transaction.warehouse_id) if transaction.warehouse_id else None
        
        return {
            'transaction_id': transaction.id,
            'transaction_type': transaction.transaction_type,
            'transaction_type_cn': self._get_transaction_type_cn(transaction.transaction_type),
            'material_code': material.code if material else '',
            'material_name': material.name if material else '',
            'warehouse_name': warehouse.name if warehouse else '',
            'quantity': float(transaction.quantity or 0),
            'reference_no': transaction.reference_no,
            'remarks': transaction.remarks,
            'created_by': transaction.created_by,
            'created_at': to_utc_iso(transaction.created_at) if transaction.created_at else None
        }
    
    def _get_transaction_type_cn(self, transaction_type):
        """获取交易类型中文描述"""
        type_map = {
            'in': '入库',
            'out': '出库',
            'transfer': '调拨'
        }
        return type_map.get(transaction_type, transaction_type)

class InventoryCheckResource(Resource):
    """库存盘点API"""

    method_decorators = {
        'get': [require_material_perm('material:inventory_view')],
        'post': [require_material_perm('material:inventory_edit')],
        'put': [require_material_perm('material:inventory_edit')],
        'delete': [require_material_perm('material:inventory_edit')],
    }

    def get(self, check_id=None):
        """获取盘点记录"""
        from enhanced_app import app, InventoryCheck, InventoryCheckDetail
        db = get_db()
            
        if check_id:
            # 获取单个盘点记录详情
            check = db.session.get(InventoryCheck, check_id)
            if not check:
                return {'error': '盘点记录不存在'}, 404
                
            # 获取盘点明细
            details = db.session.query(InventoryCheckDetail).filter_by(check_id=check_id).all()
                
            return {
                'check': check.to_dict(),
                'details': [detail.to_dict() for detail in details]
            }
        else:
            # 获取盘点记录列表
            page, per_page = clamp_pagination(
                request.args.get('page'), request.args.get('per_page'), default_per_page=20)
            warehouse_id = request.args.get('warehouse_id')
            check_type = request.args.get('check_type')
            status = request.args.get('status')
                
            query = db.session.query(InventoryCheck)
                
            if warehouse_id:
                query = query.filter_by(warehouse_id=warehouse_id)
            if check_type:
                query = query.filter_by(check_type=check_type)
            if status:
                query = query.filter_by(status=status)
                
            checks = query.order_by(InventoryCheck.created_at.desc()).paginate(
                page=page, per_page=per_page, error_out=False
            )
                
            return {
                'checks': [check.to_dict() for check in checks.items],
                'total': checks.total,
                'pages': checks.pages,
                'current_page': page
            }
    
    def post(self, check_id=None):
        """创建盘点单"""
        from enhanced_app import app, InventoryCheck, InventoryCheckDetail, Inventory, Material, Location
        data = request.get_json()
        # 在原始请求上下文中解析登录用户，避免嵌套 app_context 丢失 JWT 上下文
        try:
            from flask_jwt_extended import get_jwt_identity
            created_by = int(data.get('created_by') or get_jwt_identity())
        except Exception:
            created_by = None
        db = get_db()
            
        # 验证必填字段
        required_fields = ['warehouse_id', 'check_type', 'check_date']
        for field in required_fields:
            if field not in data or not data[field]:
                return {'error': f'字段{field}是必填的'}, 400
            
        # 生成盘点单号
        check_number = f"CHK{naive_now().strftime('%Y%m%d%H%M%S')}"
        try:
            check_date = datetime.strptime(data['check_date'], '%Y-%m-%d')
        except (TypeError, ValueError):
            check_date = naive_now()
        # 创建盘点单
        check = InventoryCheck(
            check_no=check_number,
            check_number=check_number,
            warehouse_id=data['warehouse_id'],
            check_type=data['check_type'],
            check_date=check_date,
            checked_by=created_by,
            status='draft'
        )
            
        db.session.add(check)
        db.session.flush()  # 获取check的ID
            
        # 根据盘点类型生成盘点明细
        if data['check_type'] == 'full':
            # 全盘：盘点仓库中所有物料
            inventories = db.session.query(Inventory).filter_by(
                warehouse_id=data['warehouse_id']
            ).all()
        else:
            # 循环盘点：只盘点部分物料（这里简化处理，实际可根据策略选择）
            inventories = db.session.query(Inventory).filter_by(
                warehouse_id=data['warehouse_id']
            ).limit(50).all()
            
        # 创建盘点明细
        for inventory in inventories:
            detail = InventoryCheckDetail(
                check_id=check.id,
                material_id=inventory.material_id,
                warehouse_id=inventory.warehouse_id,
                location_id=inventory.location_id,
                system_quantity=inventory.quantity,
                actual_quantity=None,
                checked_at=None
            )
            db.session.add(detail)
            
        # 更新盘点单的总项数
        check.total_items = len(inventories)
            
        db.session.commit()
            
        return {
            'message': '盘点单创建成功',
            'check_id': check.id,
            'check_number': check.check_number,
            'total_items': check.total_items
        }, 201
    
    def put(self, check_id):
        """更新盘点单状态或明细"""
        from enhanced_app import app, InventoryCheck, InventoryCheckDetail
        db = get_db()
        data = request.get_json(silent=True) or {}
            
        check = db.session.get(InventoryCheck, check_id)
        if not check:
            return {'error': '盘点记录不存在'}, 404
            
        new_status = data.get('status')
        if new_status is not None and new_status not in (
                'draft', 'counting', 'reviewing', 'pending_approval', 'completed', 'cancelled'):
            return {'error': '无效的盘点状态'}, 400

        # 更新盘点明细；未提交的行保持未盘点状态，不能默认写成盘亏 0。
        if isinstance(data.get('details'), list):
            for detail_data in data['details']:
                if not isinstance(detail_data, dict) or not detail_data.get('id'):
                    continue
                detail = db.session.get(InventoryCheckDetail, detail_data['id'])
                if detail and detail.check_id == check_id and 'actual_quantity' in detail_data:
                    try:
                        actual_quantity = float(detail_data['actual_quantity'])
                    except (TypeError, ValueError):
                        return {'error': '实盘数量必须为数字'}, 400
                    if actual_quantity < 0:
                        return {'error': '实盘数量不能为负数'}, 400
                    was_checked = detail.checked_at is not None
                    detail.actual_quantity = actual_quantity
                    system_quantity = detail.system_quantity or 0
                    detail.difference = actual_quantity - system_quantity
                    detail.variance_quantity = detail.difference
                    detail.checked_by = detail_data.get('checked_by', 'system')
                    detail.checked_at = now_china()
                    if 'reason' in detail_data:
                        detail.reason = detail_data['reason']

                    # 以 checked_at 去重，实盘为 0 的行也只计一次。
                    if not was_checked:
                        check.checked_items = min(
                            check.total_items or 0, (check.checked_items or 0) + 1)

        if new_status == 'completed':
            unchecked = db.session.query(InventoryCheckDetail).filter(
                InventoryCheckDetail.check_id == check_id,
                db.or_(
                    InventoryCheckDetail.checked_at.is_(None),
                    InventoryCheckDetail.actual_quantity.is_(None)
                )
            ).count()
            if unchecked:
                db.session.rollback()
                return {'error': f'还有 {unchecked} 项未录入实盘数量，不能完成盘点'}, 400
            # D-05：差异审批通过后生成盘盈/盘亏调整单并过账，禁止直接改 inventories.quantity
            from services.stock_service import post_stock
            from services.material_support import (
                MaterialError, qty as _qty, price as _price,
                next_doc_no, current_user_id, audit_log,
            )
            from models.materials_flow import StockDocument
            details = db.session.query(InventoryCheckDetail).filter_by(check_id=check_id).all()
            # 按物料+仓库+库位分组：实盘汇总与账面实际库存比较，避免 system_quantity
            # 与账面不一致时产生无依据的盘亏（账实一致口径 §18.3）
            groups = {}
            for d in details:
                key = (d.material_id, d.warehouse_id, d.location_id)
                groups.setdefault(key, []).append(d)
            lines = []
            for key, group in groups.items():
                material_id, warehouse_id, location_id = key
                actual_sum = _qty(sum(float(d.actual_quantity or 0) for d in group))
                inv_rows = db.session.query(Inventory).filter_by(
                    material_id=material_id, warehouse_id=warehouse_id,
                    location_id=location_id).all()
                book_qty = _qty(sum(float(r.quantity or 0) for r in inv_rows))
                variance = _qty(actual_sum - book_qty)
                unit_cost = _price(group[0].unit_cost or (inv_rows[0].unit_cost if inv_rows else 0) or 0)
                group[0].variance_quantity = variance
                group[0].variance_amount = round(variance * unit_cost, 2)
                for d in group[1:]:
                    d.variance_quantity = 0
                    d.variance_amount = 0
                for d in group:
                    d.adjustment_doc_no = check.check_no
                    d.approved_by = current_user_id()
                    d.approved_at = now_china()
                if abs(variance) < 1e-6:
                    continue
                lines.append({
                    'material_id': material_id,
                    'warehouse_id': warehouse_id,
                    'location_id': location_id,
                    'batch_no': inv_rows[0].batch_no if inv_rows else '',
                    'direction': 'in' if variance > 0 else 'out',
                    'quantity': abs(variance),
                    'unit_cost': unit_cost,
                    'reason': group[0].reason or '盘点差异调整',
                })
            if lines:
                adj_no = next_doc_no(StockDocument, StockDocument.doc_no, 'CHK')
                try:
                    post_stock(adj_no, 'adjustment', lines,
                               operator_id=current_user_id(),
                               idempotency_key=f'check:{check_id}:{check.check_no}',
                               remark=f'盘点差异调整 {check.check_no}',
                               commit=False)
                except MaterialError as e:
                    db.session.rollback()
                    return e.to_response()
            check.status = 'completed'
            check.completed_at = now_china()
            check.variance_quantity = round(sum(float(d.variance_quantity or 0) for d in details), 3)
            check.variance_amount = round(sum(float(d.variance_amount or 0) for d in details), 2)
        elif new_status:
            check.status = new_status

        db.session.commit()

        return {'message': '盘点单更新成功', 'status': check.status}
    
    def delete(self, check_id):
        """删除盘点单"""
        from enhanced_app import app, InventoryCheck, InventoryCheckDetail
        db = get_db()
            
        check = db.session.get(InventoryCheck, check_id)
        if not check:
            return {'error': '盘点记录不存在'}, 404
            
        # 只能删除草稿状态的盘点单
        if check.status != 'draft':
            return {'error': '只能删除草稿状态的盘点单'}, 400
            
        # 删除盘点明细
        db.session.query(InventoryCheckDetail).filter_by(check_id=check_id).delete()
            
        # 删除盘点单
        db.session.delete(check)
        db.session.commit()
            
        return {'message': '盘点单删除成功'}

class InventoryAlertResource(Resource):
    """库存预警API"""

    method_decorators = {'get': [require_material_perm('material:inventory_view')]}

    def get(self):
        """获取库存预警信息（D-01：统一基于 erp_inventory_alerts，字段口径一致）"""
        from enhanced_app import app
        from models.materials_flow import InventoryAlert
        db = get_db()
        query = db.session.query(InventoryAlert, Material, Warehouse).outerjoin(
            Material, InventoryAlert.material_id == Material.id
        ).outerjoin(Warehouse, InventoryAlert.warehouse_id == Warehouse.id)
        status = request.args.get('status')
        if status:
            query = query.filter(InventoryAlert.status == status)
        else:
            query = query.filter(InventoryAlert.status == 'active')
        rows = query.order_by(InventoryAlert.last_triggered_at.desc()).limit(500).all()

        alerts = [{
            'id': alert.id,
            'rule_code': alert.rule_code,
            'alert_type': alert.alert_type,
            'severity': alert.severity,
            'status': alert.status,
            'material_id': alert.material_id,
            'material_code': material.code if material else '',
            'material_name': material.name if material else '',
            'warehouse_name': warehouse.name if warehouse else '',
            'current_value': float(alert.current_value or 0),
            'threshold_value': float(alert.threshold_value or 0),
            'title': alert.title,
            'message': alert.message,
            'doc_no': alert.doc_no,
            'first_triggered_at': to_utc_iso(alert.first_triggered_at),
            'last_triggered_at': to_utc_iso(alert.last_triggered_at),
        } for alert, material, warehouse in rows]

        from api.materials_flow import alerts_list
        payload = alerts_list()
        payload['alerts'] = alerts
        return payload

# 物料导入导出 API (F-004-08)
@materials_bp.route('/export', methods=['GET'])
@require_material_perm('material:export')
def export_materials():
    """导出物料数据为Excel"""
    from enhanced_app import app
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill
    from datetime import datetime
    
    db = get_db()
    MaterialCategory, Material, Warehouse, Location, Inventory, SerialNumber, InventoryTransaction, _ = get_models()
        
    category_id = request.args.get('category_id', type=int)
        
    query = db.session.query(Material)
    if category_id:
        query = query.filter(Material.category_id == category_id)
        
    materials = query.all()
        
    wb = Workbook()
    ws = wb.active
    ws.title = "物料数据"
        
    headers = ['物料编码', '物料名称', '规格型号', '单位', '分类', 
               '安全库存', '供应商', '供应商编码', '单价', '状态', '创建时间']
        
    header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
        
    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center', vertical='center')
        
    category_map = {}
    categories = db.session.query(MaterialCategory).all()
    for cat in categories:
        category_map[cat.id] = cat.name
        
    for row_idx, m in enumerate(materials, 2):
        ws.cell(row=row_idx, column=1, value=m.code)
        ws.cell(row=row_idx, column=2, value=m.name)
        ws.cell(row=row_idx, column=3, value=m.spec or '')
        ws.cell(row=row_idx, column=4, value=m.unit or '')
        ws.cell(row=row_idx, column=5, value=category_map.get(m.category_id, ''))
        ws.cell(row=row_idx, column=6, value=m.safety_stock or 0)
        ws.cell(row=row_idx, column=7, value=m.supplier or '')
        ws.cell(row=row_idx, column=8, value=m.supplier_code or '')
        ws.cell(row=row_idx, column=9, value=float(m.unit_cost or 0))
        ws.cell(row=row_idx, column=10, value=m.status or 'active')
        ws.cell(row=row_idx, column=11, value=m.created_at.strftime('%Y-%m-%d %H:%M:%S') if m.created_at else '')
        
    for col in range(1, len(headers) + 1):
        ws.column_dimensions[chr(64 + col)].width = 15
        
    from io import BytesIO
    output = BytesIO()
    wb.save(output)
    output.seek(0)
        
    filename = f"materials_{naive_now().strftime('%Y%m%d_%H%M%S')}.xlsx"

    from services.material_support import audit_log
    audit_log('export_materials', 'material_export', None,
              details={'category_id': category_id, 'row_count': len(materials),
                       'filename': filename})
    db.session.commit()

    return output.getvalue(), 200, {
        'Content-Type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'Content-Disposition': f'attachment; filename={filename}'
    }


@materials_bp.route('/import', methods=['POST'])
@require_material_perm('material:import')
def import_materials():
    """导入物料数据（Excel格式）"""
    from enhanced_app import app
    from openpyxl import load_workbook
    
    db = get_db()
        
    if 'file' not in request.files:
        return jsonify({'error': '请上传文件'}), 400
        
    file = request.files['file']
    if not file.filename.endswith(('.xlsx', '.xls')):
        return jsonify({'error': '只支持Excel文件格式(.xlsx, .xls)'}), 400
        
    try:
        wb = load_workbook(file)
        ws = wb.active
            
        headers = [cell.value for cell in ws[1]]
        header_map = {
            '物料编码': 'material_code',
            '物料名称': 'name',
            '规格型号': 'specification',
            '单位': 'unit',
            '分类': 'category_name',
            '安全库存': 'safety_stock',
            '供应商': 'supplier',
            '供应商编码': 'supplier_code',
            '单价': 'unit_cost'
        }
            
        category_map = {}
        categories = db.session.query(MaterialCategory).all()
        for cat in categories:
            category_map[cat.name] = cat.id
            
        imported_count = 0
        error_rows = []
            
        for row_num, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            if not row[0]:
                continue
                    
            try:
                row_data = dict(zip(headers, row))
                material_code = row_data.get('物料编码', '')
                    
                if not material_code:
                    error_rows.append(f"第{row_num}行: 物料编码不能为空")
                    continue
                    
                existing = db.session.query(Material).filter_by(code=material_code).first()
                if existing:
                    error_rows.append(f"第{row_num}行: 物料编码 {material_code} 已存在")
                    continue
                    
                category_name = row_data.get('分类', '')
                category_id = category_map.get(category_name)
                    
                material = Material(
                    code=material_code,
                    name=row_data.get('物料名称', ''),
                    spec=row_data.get('规格型号', ''),
                    unit=row_data.get('单位', '个') or '个',
                    category_id=category_id,
                    safety_stock=float(row_data.get('安全库存', 0) or 0),
                    supplier=row_data.get('供应商', ''),
                    supplier_code=row_data.get('供应商编码', ''),
                    unit_cost=float(row_data.get('单价', 0) or 0),
                    status='draft'  # R-MAT-05：导入统一进入 draft，需审批后生效
                )
                    
                db.session.add(material)
                imported_count += 1
                    
            except Exception as e:
                error_rows.append(f"第{row_num}行: {str(e)}")
            
        from services.material_support import audit_log
        audit_log('import_materials', 'material_export', None,
                  details={'filename': file.filename, 'imported_count': imported_count,
                           'error_rows': error_rows})
        db.session.commit()
            
        return jsonify({
            'message': f'成功导入 {imported_count} 条数据',
            'imported_count': imported_count,
            'errors': error_rows[:10] if len(error_rows) > 10 else error_rows
        }), 201
            
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f'导入失败: {str(e)}'}), 500


# ==================== 物料统计报表 API (F-007-05) ====================

@materials_bp.route('/reports/inventory-value', methods=['GET'])
@require_material_perm('material:view_reports')
def get_inventory_value():
    """获取库存总价值统计"""
    from enhanced_app import app
    db = get_db()
    MaterialCategory, Material, Warehouse, Location, Inventory, SerialNumber, InventoryTransaction, _ = get_models()
        
    category_id = request.args.get('category_id', type=int)
    warehouse_id = request.args.get('warehouse_id', type=int)
        
    query = db.session.query(
        Material.id,
        Material.code,
        Material.name,
        MaterialCategory.name.label('category_name'),
        Warehouse.name.label('warehouse_name'),
        func.sum(Inventory.quantity).label('total_quantity'),
        Material.unit_cost
    ).join(
        MaterialCategory, Material.category_id == MaterialCategory.id
    ).join(
        Inventory, Material.id == Inventory.material_id
    ).join(
        Warehouse, Inventory.warehouse_id == Warehouse.id
    )
        
    if category_id:
        query = query.filter(Material.category_id == category_id)
    if warehouse_id:
        query = query.filter(Inventory.warehouse_id == warehouse_id)
        
    query = query.group_by(
        Material.id, Material.code, Material.name, MaterialCategory.name, Warehouse.name, Material.unit_cost
    )
        
    results = query.all()
        
    total_value = 0
    inventory_data = []
        
    for row in results:
        quantity = float(row.total_quantity or 0)
        unit_cost = float(row.unit_cost or 0)
        item_value = quantity * unit_cost
        total_value += item_value
            
        inventory_data.append({
            'material_id': row.id,
            'material_code': row.code,
            'material_name': row.name,
            'category_name': row.category_name,
            'warehouse_name': row.warehouse_name,
            'total_quantity': quantity,
            'unit_cost': unit_cost,
            'total_value': round(item_value, 2)
        })
        
    category_stats = {}
    for item in inventory_data:
        cat = item['category_name']
        if cat not in category_stats:
            category_stats[cat] = {'total_value': 0, 'count': 0}
        category_stats[cat]['total_value'] += item['total_value']
        category_stats[cat]['count'] += 1
        
    return jsonify({
        'total_value': round(total_value, 2),
        'inventory_data': inventory_data,
        'category_stats': [
            {'category': k, 'total_value': round(v['total_value'], 2), 'count': v['count']}
            for k, v in category_stats.items()
        ]
    })


@materials_bp.route('/reports/top-materials', methods=['GET'])
@require_material_perm('material:view_reports')
def get_top_materials():
    """获取出入库频率Top10物料"""
    from enhanced_app import app
    db = get_db()
    MaterialCategory, Material, Warehouse, Location, Inventory, SerialNumber, InventoryTransaction, _ = get_models()
        
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    top_n = request.args.get('top_n', 10, type=int)
    warehouse_id = request.args.get('warehouse_id', type=int)
        
    query = db.session.query(
        Material.id,
        Material.code,
        Material.name,
        MaterialCategory.name.label('category_name'),
        func.count(InventoryTransaction.id).label('transaction_count'),
        func.sum(
            db.case(
                (InventoryTransaction.transaction_type == 'in', InventoryTransaction.quantity),
                else_=0
            )
        ).label('total_in'),
        func.sum(
            db.case(
                (InventoryTransaction.transaction_type == 'out', InventoryTransaction.quantity),
                else_=0
            )
        ).label('total_out')
    ).join(
        InventoryTransaction, Material.id == InventoryTransaction.material_id
    ).join(
        MaterialCategory, Material.category_id == MaterialCategory.id
    )
        
    if start_date:
        query = query.filter(InventoryTransaction.created_at >= start_date)
    if end_date:
        query = query.filter(InventoryTransaction.created_at <= end_date)
    if warehouse_id:
        query = query.filter(InventoryTransaction.warehouse_id == warehouse_id)
        
    query = query.group_by(
        Material.id, Material.code, Material.name, MaterialCategory.name
    ).order_by(
        func.count(InventoryTransaction.id).desc()
    ).limit(top_n)
        
    results = query.all()
        
    top_materials = []
    for row in results:
        top_materials.append({
            'material_id': row.id,
            'material_code': row.code,
            'material_name': row.name,
            'category_name': row.category_name,
            'transaction_count': row.transaction_count,
            'total_in': float(row.total_in or 0),
            'total_out': float(row.total_out or 0)
        })
        
    return jsonify({
        'top_materials': top_materials,
        'start_date': start_date,
        'end_date': end_date
    })


@materials_bp.route('/reports/material-turnover', methods=['GET'])
@require_material_perm('material:view_reports')
def get_material_turnover():
    """获取物料周转率统计"""
    from enhanced_app import app
    db = get_db()
    MaterialCategory, Material, Warehouse, Location, Inventory, SerialNumber, InventoryTransaction, _ = get_models()
        
    days = request.args.get('days', 30, type=int)
    category_id = request.args.get('category_id', type=int)
        
    start_date = now_china() - timedelta(days=days)
        
    query = db.session.query(
        Material.id,
        Material.code,
        Material.name,
        MaterialCategory.name.label('category_name'),
        func.sum(Inventory.quantity).label('current_stock'),
        func.sum(
            db.case(
                (InventoryTransaction.transaction_type == 'out', InventoryTransaction.quantity),
                else_=0
            )
        ).label('total_out')
    ).join(
        Inventory, Material.id == Inventory.material_id
    ).outerjoin(
        InventoryTransaction, 
        db.and_(
            Material.id == InventoryTransaction.material_id,
            InventoryTransaction.created_at >= start_date
        )
    ).join(
        MaterialCategory, Material.category_id == MaterialCategory.id
    )
        
    if category_id:
        query = query.filter(Material.category_id == category_id)
        
    query = query.group_by(
        Material.id, Material.code, Material.name, MaterialCategory.name
    )
        
    results = query.all()
        
    turnover_data = []
    for row in results:
        current_stock = float(row.current_stock or 0)
        total_out = float(row.total_out or 0)
        turnover_rate = (total_out / current_stock * 100) if current_stock > 0 else 0
            
        turnover_data.append({
            'material_id': row.id,
            'material_code': row.code,
            'material_name': row.name,
            'category_name': row.category_name,
            'current_stock': current_stock,
            'total_out': total_out,
            'turnover_rate': round(turnover_rate, 2)
        })
        
    turnover_data.sort(key=lambda x: x['turnover_rate'], reverse=True)
        
    return jsonify({
        'turnover_data': turnover_data[:50],
        'period_days': days
    })


# 注册API路由
materials_api.add_resource(MaterialCategoryResource,
                          '/categories',
                          '/categories/<int:category_id>')
materials_api.add_resource(MaterialResource,
                          '/',
                          '/<int:material_id>')
materials_api.add_resource(WarehouseResource, 
                          '/warehouses', 
                          '/warehouses/<int:warehouse_id>')
materials_api.add_resource(LocationResource, 
                          '/locations', 
                          '/locations/<int:location_id>')
materials_api.add_resource(InventoryResource, 
                          '/inventory')
materials_api.add_resource(InventoryStatsResource,
                          '/inventory/stats')
materials_api.add_resource(InventoryTransactionResource, 
                          '/transactions', 
                          '/transactions/<int:transaction_id>')
materials_api.add_resource(SerialNumberResource, 
                          '/serial-numbers', 
                          '/serial-numbers/<int:serial_number_id>')
materials_api.add_resource(MaterialRelationshipResource, 
                          '/relationships', 
                          '/relationships/<int:relationship_id>')
materials_api.add_resource(SerialNumberTraceResource, 
                          '/serial-trace/<string:serial_number>')
materials_api.add_resource(MaterialReportResource, 
                          '/reports/inventory-summary')
materials_api.add_resource(MaterialFlowReportResource, 
                          '/reports/material-flow')
materials_api.add_resource(MaterialAlertReportResource, 
                          '/reports/material-alerts')
materials_api.add_resource(InventoryCheckResource, 
                          '/inventory-checks', 
                          '/inventory-checks/<int:check_id>')
materials_api.add_resource(InventoryAlertResource, 
                          '/alerts')