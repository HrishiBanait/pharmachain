export type User = { org: string; role: string }

export type Scan = {
  registered: boolean
  scan_count: number
  first_scan_ts: string | null
  possible_copy: boolean
  message: string
  batch?: { batchId: string; status: string; expiryDate: string }
  product?: { medicineName: string; strength: string; dosageForm: string }
  expired?: boolean
  ledger?: string
}

export type BatchView = {
  registered: boolean
  product: { medicineName: string; strength: string; dosageForm: string }
  batch: { batchId: string; status: string; expiryDate: string }
  expired: boolean
  has_flagged_transfers: boolean
}

export type Assessment = {
  assessment_id: string
  transfer_id: string
  batch_id: string
  created_ts: string
  model_version: string
  risk_score: number | null
  risk_band: string
  reason_codes: string[]
}

export type RejectedRow = { seq: number; ts: string; actor_org: string; action: string; reason_code: string; detail: string }
export type RejectedLog = { chain_ok: boolean; chain_reason: string; rows: RejectedRow[] }
export type DuplicateRow = { serial_ref: string; batch_id: string; scan_count: number; first_scan_ts: string; last_scan_ts: string; recorded_on_chain: number }
