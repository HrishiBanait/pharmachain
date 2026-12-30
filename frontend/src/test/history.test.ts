import { describe, expect, it } from 'vitest'
import { buildTimeline, type HistoryEntry, type HistTransfer } from '../history'

const reg: HistoryEntry = { txId: 't1', timestamp: '2026-12-01T10:00:00Z', value: { status: 'ACTIVE', initialQty: 1000, expiryDate: '2028-06-30', manufacturerOrg: 'ManufacturerMSP' } }
const tr = (o: Partial<HistTransfer> = {}): HistTransfer => ({
  transferId: 'T1', fromOrg: 'ManufacturerMSP', toOrg: 'WholesalerMSP', type: 'FORWARD', qty: 300, status: 'PENDING', flagged: false,
  createdTs: '2026-12-02T10:00:00Z', receivedQty: 0, receivedTs: null, ...o,
})

describe('buildTimeline', () => {
  it('starts with the registration event', () => {
    const t = buildTimeline({ batchHistory: [reg], transfers: [] })
    expect(t).toHaveLength(1)
    expect(t[0].text).toBe('Batch registered by ManufacturerMSP: 1000 units, expires 2028-06-30')
  })

  it('reports a status change only when the status differs, with its reason', () => {
    const entries: HistoryEntry[] = [
      reg,
      { txId: 't2', timestamp: '2026-12-02T10:00:00Z', value: { ...reg.value, status: 'ACTIVE' } },
      { txId: 't3', timestamp: '2026-12-03T10:00:00Z', value: { ...reg.value, status: 'QUARANTINED', statusReason: 'lab check' } },
      { txId: 't4', timestamp: '2026-12-04T10:00:00Z', value: { ...reg.value, status: 'ACTIVE', statusReason: 'lab passed' } },
    ]
    expect(buildTimeline({ batchHistory: entries, transfers: [] }).map((e) => e.text)).toEqual([
      'Batch registered by ManufacturerMSP: 1000 units, expires 2028-06-30',
      'Batch status changed to QUARANTINED: lab check',
      'Batch status changed to ACTIVE: lab passed',
    ])
  })

  it('interleaves batch and transfer events in time order', () => {
    const t = buildTimeline({
      batchHistory: [reg, { txId: 't2', timestamp: '2026-12-05T10:00:00Z', value: { ...reg.value, status: 'RECALLED', statusReason: 'recall' } }],
      transfers: [tr({ status: 'RECEIVED', receivedQty: 300, receivedTs: '2026-12-03T10:00:00Z' })],
    })
    expect(t.map((e) => e.ts)).toEqual(['2026-12-01T10:00:00Z', '2026-12-02T10:00:00Z', '2026-12-03T10:00:00Z', '2026-12-05T10:00:00Z'])
    expect(t[1].text).toBe('Shipped 300 units from ManufacturerMSP to WholesalerMSP (transfer T1)')
    expect(t[2].text).toBe('WholesalerMSP received 300 units (transfer T1)')
  })

  it('states the shortfall of a short delivery', () => {
    const t = buildTimeline({ batchHistory: [], transfers: [tr({ status: 'DISCREPANCY', receivedQty: 280, receivedTs: '2026-12-03T10:00:00Z' })] })
    expect(t[1].text).toContain('received 280 of 300 units: shortfall of 20 recorded against ManufacturerMSP')
  })

  it('marks flagged transfers', () => {
    const t = buildTimeline({ batchHistory: [], transfers: [tr({ flagged: true })] })
    expect(t[0].flagged).toBe(true)
    expect(t[0].text).toContain('Marked for review')
  })

  it('words returns as returns', () => {
    const t = buildTimeline({ batchHistory: [], transfers: [tr({ type: 'RETURN', fromOrg: 'PharmacyMSP', toOrg: 'DistributorMSP', qty: 5 })] })
    expect(t[0].text).toBe('Returned 5 units from PharmacyMSP to DistributorMSP (transfer T1)')
  })

  it('shows an auditor resolution of a stranded shipment', () => {
    const t = buildTimeline({ batchHistory: [], transfers: [tr({ status: 'RESOLVED', resolution: 'RETURN_TO_SENDER' })] })
    expect(t.at(-1)?.text).toBe('An auditor resolved the stranded shipment T1: RETURN_TO_SENDER')
  })

  it('copes with missing lists', () => {
    expect(buildTimeline({ batchHistory: null, transfers: null })).toEqual([])
    expect(buildTimeline({ batchHistory: [], transfers: [] })).toEqual([])
  })
})
