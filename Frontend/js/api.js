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
  async getFraudMetrics() {
    return this.getJson('/api/fraud-metrics');
  },
  async getRules() {
    return this.getJson('/api/rules');
  },
  async createRule(rule) {
    return this.postJson('/api/rules', rule);
  },
  async setRuleActive(ruleId, active) {
    return this.postJson(`/api/rules/${encodeURIComponent(ruleId)}/active`, { active });
  },
  async evaluateRules(transaction) {
    return this.postJson('/api/rules/evaluate', { transaction });
  },

  // Datasets & Prediction
  async getDatasets() {
    return this.getJson('/api/datasets');
  },
  async getDatasetHistory() {
    return this.getJson('/api/datasets/history');
  },
  async resolveEntities(customers) {
    return this.postJson('/api/entities/resolve', { customers });
  },
  async getPartyRisk(partyType, uploadId = '') {
    const query = uploadId ? `?upload_id=${encodeURIComponent(uploadId)}` : '';
    return this.getJson(`/api/party-risk/${encodeURIComponent(partyType)}${query}`);
  },
  async getTransactionGraph(maxEdges = 500, uploadId = '') {
    const params = new URLSearchParams({ max_edges: String(maxEdges) });
    if (uploadId) params.set('upload_id', uploadId);
    return this.getJson(`/api/transaction-graph?${params.toString()}`);
  },
  async getModelMonitoring(uploadId = '') {
    const query = uploadId ? `?upload_id=${encodeURIComponent(uploadId)}` : '';
    return this.getJson(`/api/model-monitoring${query}`);
  },
  async screenParty(name, threshold = 0.78) {
    return this.postJson('/api/screening', { name, threshold });
  },
  async getDemoWatchlist() {
    return this.getJson('/api/screening/watchlist');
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
  async downloadQuarantine(datasetId) {
    const res = await this.fetch(`/api/datasets/${encodeURIComponent(datasetId)}/quarantine`);
    if (!res.ok) {
      const error = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
      throw error;
    }
    const blob = await res.blob();
    const objectUrl = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = objectUrl;
    anchor.download = `${datasetId}_quarantine.csv`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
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
  async predict(transaction, threshold = null) {
    const body = { transaction };
    if (threshold !== null && threshold !== undefined) body.threshold = threshold;
    return this.postJson('/api/predict', body);
  },
  async predictFraud(transaction, threshold = null) {
    const body = { transaction };
    if (threshold !== null && threshold !== undefined) body.threshold = threshold;
    return this.postJson('/api/predict/fraud', body);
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
