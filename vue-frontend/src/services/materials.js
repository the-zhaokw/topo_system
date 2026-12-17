/**
 * 物料管理系统API服务
 */

import api from './api';

class MaterialsService {
  // ==================== 物料分类管理 ====================
  
  /**
   * 获取物料分类列表
   */
  async getCategories() {
    const response = await api.get('/materials/categories');
    return response;
  }

  /**
   * 获取单个物料分类详情
   */
  async getCategory(categoryId) {
    const response = await api.get(`/materials/categories/${categoryId}`);
    return response;
  }

  /**
   * 创建物料分类
   */
  async createCategory(categoryData) {
    const response = await api.post('/materials/categories', categoryData);
    return response;
  }

  /**
   * 更新物料分类
   */
  async updateCategory(categoryId, categoryData) {
    const response = await api.put(`/materials/categories/${categoryId}`, categoryData);
    return response;
  }

  /**
   * 删除物料分类
   */
  async deleteCategory(categoryId) {
    const response = await api.delete(`/materials/categories/${categoryId}`);
    return response;
  }

  // ==================== 物料主数据管理 ====================

  /**
   * 获取物料列表
   */
  async getMaterials(params = {}) {
    const response = await api.get('/materials/', { params });
    // 兼容分页对象与直接数组，并统一物料编码字段供各单据下拉框使用。
    const items = Array.isArray(response) ? response : (response?.materials || response?.items || []);
    const normalized = items.map(item => ({
      ...item,
      code: item.material_code || item.code || ''
    }));
    if (Array.isArray(response)) return normalized;
    // 数组本体兼容下拉框直接赋值；附加分页字段兼容列表页 response.items/total。
    return Object.assign(normalized, {
      items: normalized,
      materials: normalized,
      total: response?.total ?? normalized.length,
      page: response?.page,
      pages: response?.pages,
      per_page: response?.per_page
    });
  }

  /**
   * 获取单个物料详情
   */
  async getMaterial(materialId) {
    const response = await api.get(`/materials/${materialId}`);
    return response;
  }

  /**
   * 创建物料
   */
  async createMaterial(materialData) {
    const response = await api.post('/materials/', materialData);
    return response;
  }

  /**
   * 更新物料
   */
  async updateMaterial(materialId, materialData) {
    const response = await api.put(`/materials/${materialId}`, materialData);
    return response;
  }

  /**
   * 删除物料
   */
  async deleteMaterial(materialId) {
    const response = await api.delete(`/materials/${materialId}`);
    return response;
  }

  // ==================== 仓库管理 ====================

  /**
   * 获取仓库列表
   */
  async getWarehouses() {
    const response = await api.get('/materials/warehouses');
    return response;
  }

  /**
   * 获取单个仓库详情
   */
  async getWarehouse(warehouseId) {
    const response = await api.get(`/materials/warehouses/${warehouseId}`);
    return response;
  }

  /**
   * 创建仓库
   */
  async createWarehouse(warehouseData) {
    const response = await api.post('/materials/warehouses', warehouseData);
    return response;
  }

  /**
   * 更新仓库
   */
  async updateWarehouse(warehouseId, warehouseData) {
    const response = await api.put(`/materials/warehouses/${warehouseId}`, warehouseData);
    return response;
  }

  /**
   * 删除仓库
   */
  async deleteWarehouse(warehouseId) {
    const response = await api.delete(`/materials/warehouses/${warehouseId}`);
    return response;
  }

  // ==================== 库位管理 ====================

  /**
   * 获取库位列表
   */
  async getLocations(warehouseId = null) {
    const params = warehouseId ? { warehouse_id: warehouseId } : {};
    const response = await api.get('/materials/locations', { params });
    return response;
  }

  /**
   * 获取单个库位详情
   */
  async getLocation(locationId) {
    const response = await api.get(`/materials/locations/${locationId}`);
    return response;
  }

  /**
   * 创建库位
   */
  async createLocation(locationData) {
    const response = await api.post('/materials/locations', locationData);
    return response;
  }

  /**
   * 更新库位
   */
  async updateLocation(locationId, locationData) {
    const response = await api.put(`/materials/locations/${locationId}`, locationData);
    return response;
  }

  /**
   * 删除库位
   */
  async deleteLocation(locationId) {
    const response = await api.delete(`/materials/locations/${locationId}`);
    return response;
  }

  // ==================== 库存管理 ====================

  /**
   * 获取库存列表
   */
  async getInventory(params = {}) {
    const response = await api.get('/materials/inventory', { params });
    return response;
  }

  /**
   * 获取库存统计
   */
  async getInventoryStats() {
    const response = await api.get('/materials/inventory/stats');
    return response;
  }

  // ==================== 库存交易管理 ====================

  /**
   * 获取库存交易列表
   */
  async getTransactions(params = {}) {
    const response = await api.get('/materials/transactions', { params });
    return response;
  }

  /**
   * 获取单个交易详情
   */
  async getTransaction(transactionId) {
    const response = await api.get(`/materials/transactions/${transactionId}`);
    return response;
  }

  /**
   * 创建库存交易
   */
  async createTransaction(transactionData) {
    const response = await api.post('/materials/transactions', transactionData);
    return response;
  }

  // ==================== 序列号管理 ====================

  /**
   * 获取序列号列表
   */
  async getSerialNumbers(params = {}) {
    const response = await api.get('/materials/serial-numbers', { params });
    return response;
  }

  /**
   * 获取单个序列号详情
   */
  async getSerialNumber(serialNumberId) {
    const response = await api.get(`/materials/serial-numbers/${serialNumberId}`);
    return response;
  }

  /**
   * 创建序列号
   */
  async createSerialNumber(serialNumberData) {
    const response = await api.post('/materials/serial-numbers', serialNumberData);
    return response;
  }

  /**
   * 更新序列号
   */
  async updateSerialNumber(serialNumberId, serialNumberData) {
    const response = await api.put(`/materials/serial-numbers/${serialNumberId}`, serialNumberData);
    return response;
  }

  // ==================== 物料关系管理 ====================

  /**
   * 获取物料关系列表
   */
  async getRelationships(params = {}) {
    const response = await api.get('/materials/relationships', { params });
    return response;
  }

  /**
   * 创建物料关系
   */
  async createRelationship(relationshipData) {
    const response = await api.post('/materials/relationships', relationshipData);
    return response;
  }

  /**
   * 删除物料关系
   */
  async deleteRelationship(relationshipId) {
    const response = await api.delete(`/materials/relationships/${relationshipId}`);
    return response;
  }

  // ==================== 物料统计报表 (F-007-05) ====================

  /**
   * 获取库存总价值统计
   */
  async getInventoryValue(params = {}) {
    const response = await api.get('/materials/reports/inventory-value', { params });
    return response;
  }

  /**
   * 获取出入库频率Top物料
   */
  async getTopMaterials(params = {}) {
    const response = await api.get('/materials/reports/top-materials', { params });
    return response;
  }

  /**
   * 获取库存汇总报表
   */
  async getInventorySummary(params = {}) {
    const response = await api.get('/materials/reports/inventory-summary', { params });
    return response;
  }

  /**
   * 获取物料流水报表
   */
  async getTransactionReport(params = {}) {
    const response = await api.get('/materials/reports/material-flow', { params });
    return response;
  }

  /**
   * 获取库存预警信息
   */
  async getInventoryAlerts(params = {}) {
    const response = await api.get('/materials/alerts', { params });
    return response;
  }

  /**
   * 获取物料预警报表
   */
  async getMaterialAlerts(params = {}) {
    const response = await api.get('/materials/reports/material-alerts', { params });
    return response;
  }

  /**
   * 获取物料周转率统计
   */
  async getMaterialTurnover(params = {}) {
    const response = await api.get('/materials/reports/material-turnover', { params });
    return response;
  }

  // ==================== ERP 物料管理扩展 ====================

  // 库存盘点（原有接口）
  async getInventoryChecks(params = {}) {
    return api.get('/materials/inventory-checks', { params });
  }
  async getInventoryCheck(checkId) {
    return api.get(`/materials/inventory-checks/${checkId}`);
  }
  async createInventoryCheck(data) {
    return api.post('/materials/inventory-checks', data);
  }
  async updateInventoryCheck(checkId, data) {
    return api.put(`/materials/inventory-checks/${checkId}`, data);
  }
  async deleteInventoryCheck(checkId) {
    return api.delete(`/materials/inventory-checks/${checkId}`);
  }

  // 计量单位与换算
  async getUnits(params = {}) {
    return api.get('/materials/units', { params });
  }
  async createUnit(data) {
    return api.post('/materials/units', data);
  }
  async updateUnit(id, data) {
    return api.put(`/materials/units/${id}`, data);
  }
  async deleteUnit(id) {
    return api.delete(`/materials/units/${id}`);
  }
  async getUnitConversions() {
    return api.get('/materials/unit-conversions');
  }
  async createUnitConversion(data) {
    return api.post('/materials/unit-conversions', data);
  }
  async updateUnitConversion(id, data) {
    return api.put(`/materials/unit-conversions/${id}`, data);
  }
  async deleteUnitConversion(id) {
    return api.delete(`/materials/unit-conversions/${id}`);
  }

  // 供应商主数据
  async getSuppliers(params = {}) {
    return api.get('/materials/suppliers', { params });
  }
  async getSupplier(id) {
    return api.get(`/materials/suppliers/${id}`);
  }
  async createSupplier(data) {
    return api.post('/materials/suppliers', data);
  }
  async updateSupplier(id, data) {
    return api.put(`/materials/suppliers/${id}`, data);
  }
  async deleteSupplier(id) {
    return api.delete(`/materials/suppliers/${id}`);
  }
  async getSupplierMaterials(params = {}) {
    return api.get('/materials/supplier-materials', { params });
  }
  async createSupplierMaterial(data) {
    return api.post('/materials/supplier-materials', data);
  }
  async updateSupplierMaterial(id, data) {
    return api.put(`/materials/supplier-materials/${id}`, data);
  }
  async deleteSupplierMaterial(id) {
    return api.delete(`/materials/supplier-materials/${id}`);
  }

  // 采购申请
  async getRequisitions(params = {}) {
    return api.get('/materials/requisitions', { params });
  }
  async getRequisition(id) {
    return api.get(`/materials/requisitions/${id}`);
  }
  async createRequisition(data) {
    return api.post('/materials/requisitions', data);
  }
  async updateRequisition(id, data) {
    return api.put(`/materials/requisitions/${id}`, data);
  }
  async deleteRequisition(id) {
    return api.delete(`/materials/requisitions/${id}`);
  }
  async requisitionAction(id, action) {
    return api.post(`/materials/requisitions/${id}/${action}`);
  }

  // 采购订单与收货
  async getPurchaseOrders(params = {}) {
    return api.get('/materials/purchase-orders', { params });
  }
  async getPurchaseOrder(id) {
    return api.get(`/materials/purchase-orders/${id}`);
  }
  async createPurchaseOrder(data) {
    return api.post('/materials/purchase-orders', data);
  }
  async updatePurchaseOrder(id, data) {
    return api.put(`/materials/purchase-orders/${id}`, data);
  }
  async deletePurchaseOrder(id) {
    return api.delete(`/materials/purchase-orders/${id}`);
  }
  async purchaseOrderAction(id, action) {
    return api.post(`/materials/purchase-orders/${id}/${action}`);
  }
  async receivePurchaseOrder(id, data) {
    return api.post(`/materials/purchase-orders/${id}/receive`, data);
  }
  async getGoodsReceipts(params = {}) {
    return api.get('/materials/goods-receipts', { params });
  }
  async getGoodsReceipt(id) {
    return api.get(`/materials/goods-receipts/${id}`);
  }

  // 销售订单与发货
  async getSalesOrders(params = {}) {
    return api.get('/materials/sales-orders', { params });
  }
  async getSalesOrder(id) {
    return api.get(`/materials/sales-orders/${id}`);
  }
  async createSalesOrder(data) {
    return api.post('/materials/sales-orders', data);
  }
  async updateSalesOrder(id, data) {
    return api.put(`/materials/sales-orders/${id}`, data);
  }
  async deleteSalesOrder(id) {
    return api.delete(`/materials/sales-orders/${id}`);
  }
  async salesOrderAction(id, action) {
    return api.post(`/materials/sales-orders/${id}/${action}`);
  }
  async shipSalesOrder(id, data) {
    return api.post(`/materials/sales-orders/${id}/ship`, data);
  }
  async getDeliveryNotes(params = {}) {
    return api.get('/materials/delivery-notes', { params });
  }
  async getDeliveryNote(id) {
    return api.get(`/materials/delivery-notes/${id}`);
  }

  // 批次 / 预留 / BOM
  async getBatches(params = {}) {
    return api.get('/materials/batches', { params });
  }
  async getBatch(id) {
    return api.get(`/materials/batches/${id}`);
  }
  async createBatch(data) {
    return api.post('/materials/batches', data);
  }
  async updateBatch(id, data) {
    return api.put(`/materials/batches/${id}`, data);
  }
  async deleteBatch(id) {
    return api.delete(`/materials/batches/${id}`);
  }
  async getReservations(params = {}) {
    return api.get('/materials/reservations', { params });
  }
  async createReservation(data) {
    return api.post('/materials/reservations', data);
  }
  async reservationAction(id, action) {
    return api.post(`/materials/reservations/${id}/${action}`);
  }
  async getBoms(params = {}) {
    return api.get('/materials/boms', { params });
  }
  async getBom(id) {
    return api.get(`/materials/boms/${id}`);
  }
  async createBom(data) {
    return api.post('/materials/boms', data);
  }
  async updateBom(id, data) {
    return api.put(`/materials/boms/${id}`, data);
  }
  async deleteBom(id) {
    return api.delete(`/materials/boms/${id}`);
  }

  // ERP 工作台与经营报表
  async getErpDashboard() {
    return api.get('/materials/erp/dashboard');
  }
  async getErpReport(type, params = {}) {
    return api.get(`/materials/erp/reports/${type}`, { params });
  }
}

export default new MaterialsService();