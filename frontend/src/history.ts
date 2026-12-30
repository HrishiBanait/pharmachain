export type HistoryEntry = {
  txId: string
  timestamp: string
  isDelete?: boolean
  value?: { status?: string; statusReason?: string; initialQty?: number; expiryDate?: string; manufacturerOrg?: string }
}

export type HistTransfer = {
  transferId: string
  fromOrg: string
  toOrg: string
  type: string
  qty: number
  status: string
  flagged: boolean
  createdTs: string
  receivedQty?: number
  receivedTs?: string | null
  resolution?: string
}

export type HistoryView = { batchHistory: HistoryEntry[] | null; transfers: HistTransfer[] | null }
export type TimelineEvent = { ts: string; text: string; flagged: boolean }

const time = (ts: string) => {
  const t = Date.parse(ts)
  return Number.isNaN(t) ? 0 : t
}

/** Merges the batch's own history and its transfers into one chronological list. */
export function buildTimeline(h: HistoryView): TimelineEvent[] {
  const events: (TimelineEvent & { order: number })[] = []
  let order = 0
  const add = (ts: string, text: string, flagged = false) => events.push({ ts, text, flagged, order: order++ })

  const hist = [...(h.batchHistory ?? [])].sort((a, b) => time(a.timestamp) - time(b.timestamp))
  let prev: string | undefined
  hist.forEach((e, i) => {
    const v = e.value
    if (!v || e.isDelete) return
    if (i === 0) add(e.timestamp, `Batch registered by ${v.manufacturerOrg ?? 'the manufacturer'}: ${v.initialQty ?? '?'} units, expires ${v.expiryDate ?? 'unknown'}`)
    else if (v.status && v.status !== prev) add(e.timestamp, `Batch status changed to ${v.status}${v.statusReason ? `: ${v.statusReason}` : ''}`)
    if (v.status) prev = v.status
  })

  for (const t of h.transfers ?? []) {
    const verb = t.type === 'RETURN' ? 'Returned' : 'Shipped'
    add(t.createdTs, `${verb} ${t.qty} units from ${t.fromOrg} to ${t.toOrg} (transfer ${t.transferId})${t.flagged ? '. Marked for review' : ''}`, t.flagged)
    const got = t.receivedQty ?? 0
    if (t.receivedTs) {
      if (t.status === 'DISCREPANCY')
        add(t.receivedTs, `${t.toOrg} received ${got} of ${t.qty} units: shortfall of ${t.qty - got} recorded against ${t.fromOrg} (transfer ${t.transferId})`)
      else add(t.receivedTs, `${t.toOrg} received ${got} units (transfer ${t.transferId})`)
    }
    if (t.status === 'RESOLVED') add(t.receivedTs ?? t.createdTs, `An auditor resolved the stranded shipment ${t.transferId}: ${t.resolution ?? 'no resolution recorded'}`)
  }
  return events.sort((a, b) => time(a.ts) - time(b.ts) || a.order - b.order).map(({ ts, text, flagged }) => ({ ts, text, flagged }))
}
