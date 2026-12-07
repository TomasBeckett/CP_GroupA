/**
 * FCIP API Client
 * Centralized HTTP communication layer with Bearer token authentication.
 */
'use strict';

const API = {
  baseUrl: '',

  async fetch(url, options = {}) {
    const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
    const headers = {
      'Accept': 'application/json',
      ...(options.headers || {})
    };
    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }
    if (options.body && !(options.body instanceof FormData) && typeof options.body === 'object') {
      headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(options.body);
    }
    return fetch(this.baseUrl + url, { ...options, headers });
  },

  async getJson(url) {
    const res = await this.fetch(url);
    if (!res.ok) {
      const err = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
      throw err;
    }
    return res.json();
  },

  async postJson(url, body) {
    const res = await this.fetch(url, { method: 'POST', body });
    const data = await res.json().catch(() => ({ ok: false, error: `HTTP ${res.status}` }));
    if (!res.ok) throw data;
    return data;
  },

  // Auth endpoints
  async login(email, password, role) {
    const body = { email, password };
    if (role) body.role = role;
    return this.postJson('/api/auth/login', body);
  },
  async getMe() {
    return this.getJson('/api/auth/me');
  },
  async register(payload) {
    return this.postJson('/api/auth/register', payload);
  },
  async checkRegisterAvailability(fullName = '', email = '') {
    const params = new URLSearchParams();
    if (fullName) params.set('full_name', fullName);
    if (email) params.set('email', email);
    return this.getJson(`/api/auth/check-availability?${params.toString()}`);
  },
  async getAuthConfig() {
    return this.getJson('/api/auth/config');
  },

  // Dashboard & Summary
  async getSummary(threshold = 0.5) {
    return this.getJson(`/api/dashboard/summary?threshold=${threshold}`);
  },

  // Alerts
  async getAlerts(params = {}) {
    const query = new URLSearchParams(params).toString();
    return this.getJson(`/api/alerts?${query}`);
  },
  async getCriticalAccounts(params = {}) {
    const query = new URLSearchParams(params).toString();
    return this.getJson(`/api/alerts/critical-accounts?${query}`);
  },
  async getAlertDetail(id, uploadId = '') {
    const q = uploadId ? `id=${encodeURIComponent(id)}&upload_id=${encodeURIComponent(uploadId)}` : `id=${encodeURIComponent(id)}`;
    return this.getJson(`/api/alerts?${q}`);
  },
  async updateAlertStatus(alertId, status, assignee = null, notes = '') {
    return this.postJson(`/api/alerts/${encodeURIComponent(alertId)}/status`, { status, assignee, notes });
  },

  // Cases
  async getCases() {
    return this.getJson('/api/cases');
  },
  async getCaseInvestigators() {
    return this.getJson('/api/cases/investigators');
  },

  // Health & Model
  async getHealth() {
    return this.getJson('/api/health');
  },
  async getModelMetrics() {
    return this.getJson('/api/model-metrics');
  },

  // Datasets & Prediction
  async getDatasets() {
    return this.getJson('/api/datasets');
  },
  async getDatasetHistory() {
    return this.getJson('/api/datasets/history');
  },
  async detectDatasets(formData) {
    const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
    const headers = {};
    if (token) headers['Authorization'] = `Bearer ${token}`;
    const res = await fetch('/api/datasets/detect', {
      method: 'POST',
      headers,
      body: formData
    });
    return res.json();
  },
  async unifiedUpload(formData) {
    const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
    const headers = {};
    if (token) headers['Authorization'] = `Bearer ${token}`;
    const res = await fetch('/api/datasets/unified-upload', {
      method: 'POST',
      headers,
      body: formData
    });
    const data = await res.json().catch(() => ({ ok: false, error: `HTTP ${res.status}` }));
    if (!res.ok) throw data;
    return data;
  },
  async uploadDataset(formData) {
    const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
    const headers = {};
    if (token) headers['Authorization'] = `Bearer ${token}`;
    const res = await fetch('/api/datasets/upload', {
      method: 'POST',
      headers,
      body: formData
    });
    return res.json();
  },
  async uploadFraud(formData) {
    const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
    const headers = {};
    if (token) headers['Authorization'] = `Bearer ${token}`;
    const res = await fetch('/api/fraud/upload', {
      method: 'POST',
      headers,
      body: formData
    });
    return res.json();
  },
  async getFraudBatches() {
    return this.getJson('/api/fraud/batches');
  },
  async processFraud(batchId, threshold = 0.5) {
    return this.postJson('/api/fraud/process', { batch_id: batchId, threshold });
  },
  async processDataset(datasetId) {
    return this.postJson('/api/datasets/process', { dataset_id: datasetId });
  },
  async predict(transaction, threshold = 0.5) {
    return this.postJson('/api/predict', { transaction, threshold });
  },
  async resolveEntities(incoming, candidates, threshold = 0.85) {
    return this.postJson('/api/entities/resolve', { incoming, candidates, threshold });
  },
  async getScreeningEntities() {
    return this.getJson('/api/screening/entities');
  },
  async addScreeningEntity(entity) {
    return this.postJson('/api/screening/entities', entity);
  },
  async updateScreeningEntity(entityId, entity) {
    const res = await this.fetch(`/api/screening/entities/${encodeURIComponent(entityId)}`, {
      method: 'PUT',
      body: entity
    });
    const data = await res.json().catch(() => ({ ok: false, error: `HTTP ${res.status}` }));
    if (!res.ok) throw data;
    return data;
  },
  async checkScreening(name, threshold = 0.85) {
    return this.postJson('/api/screening/check', { name, threshold });
  },
  async deleteScreeningEntity(entityId) {
    const res = await this.fetch(`/api/screening/entities/${encodeURIComponent(entityId)}`, { method: 'DELETE' });
    const data = await res.json().catch(() => ({ ok: false, error: `HTTP ${res.status}` }));
    if (!res.ok) throw data;
    return data;
  },
  async getTransactionGraph(transactions) {
    return this.postJson('/api/monitoring/graph', { transactions });
  },
  async getLatestTransactionGraph() {
    return this.postJson('/api/monitoring/graph', { latest: true });
  },
  async getMonitoringRules() {
    return this.getJson('/api/monitoring/rules');
  },
  async updateMonitoringRule(ruleId, changes) {
    const res = await this.fetch(`/api/monitoring/rules/${encodeURIComponent(ruleId)}`, {
      method: 'PUT',
      body: changes
    });
    const data = await res.json().catch(() => ({ ok: false, error: `HTTP ${res.status}` }));
    if (!res.ok) throw data;
    return data;
  },
  async getEntityRisk(entityType, limit = 100) {
    return this.getJson(`/api/monitoring/entity-risk?entity_type=${encodeURIComponent(entityType)}&limit=${limit}`);
  },
  async getMonitoringStatus() {
    return this.getJson('/api/monitoring/status');
  },
  async getAmlModelMetrics() {
    return this.getJson('/api/model-metrics');
  },
  async getFraudModelMetrics() {
    return this.getJson('/api/fraud-metrics');
  },
  async generateDummy() {
    return this.postJson('/api/dummy/generate', {});
  },

  // Governance & Admin
  async getAdminUsers() {
    return this.getJson('/api/admin/users');
  },
  async approveUser(userId, role) {
    return this.postJson(`/api/admin/users/${userId}/approve`, { role });
  },
  async getAuditLogs() {
    return this.getJson('/api/audit-logs');
  },
  async logAudit(event, target, result = 'Success') {
    return this.postJson('/api/audit-logs', {
      action: event,
      target_type: 'ui',
      target_id: target,
      details: { result }
    }).catch(() => {});
  }
};

window.API = API;
