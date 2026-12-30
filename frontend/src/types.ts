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

export type Holding = {
  batchId: string
  org: string
  availableQty: number
  inTransitOutQty: number
  damagedQty: number
  disputedQty: number
  product?: { medicineName: string; strength: string; dosageForm: string }
  batch?: { status: string; expiryDate: string }
}

export type Incoming = {
  transferId: string
  batchId: string
  fromOrg: string
  toOrg: string
  type: string
  qty: number
  status: string
  flagged: boolean
  riskBand?: string
}

export type TransferResult = {
  transfer: Incoming
  risk: { risk_band: string; risk_score: number | null; reason_codes: string[]; model_version: string }
  flagged_for_review: boolean
  advisory: boolean
}

export type IssuedSerials = { batch_id: string; serials: { serial_id: string; url: string; qr_svg: string }[] }

export type AdminUser = {
  username: string
  org: string
  role: string
  active: boolean
}

export type OrgRole = {
  org: string
  role: string
}
