export const scanFirst = {
  registered: true, scan_count: 1, first_scan_ts: '2026-12-20T10:00:00Z', possible_copy: false, message: 'First verification of this pack.',
  batch: { batchId: 'B-1', status: 'ACTIVE', expiryDate: '2028-12-31' }, product: { medicineName: 'Paracetamol', strength: '500mg', dosageForm: 'tablet' }, expired: false,
}
export const scanRepeat = { ...scanFirst, scan_count: 2, possible_copy: true, message: 'This pack was already verified 1 time(s) before, first on 2026-12-20T10:00:00Z. This can mean a copied code: check the physical pack.' }
export const batchView = { registered: true, product: scanFirst.product, batch: scanFirst.batch, expired: false, has_flagged_transfers: true }
export const pending = [{ assessment_id: 'A-1', transfer_id: 'T1', batch_id: 'B-1', created_ts: '2026-12-20T10:00:00Z', model_version: 'pc-risk-0.1.0', risk_score: 0.912, risk_band: 'HIGH', reason_codes: ['QTY_DEVIATION'] }]
export const holding = { batchId: 'B-1', org: 'ManufacturerMSP', availableQty: 700, inTransitOutQty: 300, damagedQty: 0, disputedQty: 0, product: scanFirst.product, batch: { status: 'ACTIVE', expiryDate: '2028-12-31' } }
export const history = {
  batchHistory: [{ txId: 't1', timestamp: '2026-12-01T10:00:00Z', isDelete: false, value: { status: 'ACTIVE', initialQty: 1000, expiryDate: '2028-12-31', manufacturerOrg: 'ManufacturerMSP' } }],
  transfers: [{ transferId: 'T1', fromOrg: 'ManufacturerMSP', toOrg: 'WholesalerMSP', type: 'FORWARD', qty: 300, status: 'RECEIVED', flagged: true, createdTs: '2026-12-02T10:00:00Z', receivedQty: 300, receivedTs: '2026-12-02T12:00:00Z' }],
}
export const adminUsers = [{ username: 'alice', org: 'AuditorMSP', role: 'auditor', active: true }, { username: 'mike', org: 'ManufacturerMSP', role: 'manufacturer', active: true }]
export const adminOrgs = [{ org: 'AuditorMSP', role: 'auditor' }, { org: 'ManufacturerMSP', role: 'manufacturer' }]
